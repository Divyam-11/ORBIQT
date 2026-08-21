"""Earth-observation task demand.

Coordination only exists when several satellites can serve the *same customer
request*. Random global observation produces almost no such overlap at realistic
sensing footprints, so this module supplies the missing half of the problem: a
finite population of active requests that satellites compete to satisfy.

Four identities are kept deliberately separate:

    location_id       the real geographic area (equal-area cell)
    request_id        the customer task being served
    acquisition_id    one captured observation of a request
    content_signature reserved for the change-aware phase

A request stays open until enough *successful* deliveries satisfy it. A
transmission that fails the channel does not close it, so a satellite that
loses a frame to fading has not served the customer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Request:
    """One active Earth-observation task."""

    request_id: int
    lat: float
    lon: float
    location_id: int
    footprint_deg: float          # angular radius the sensor must fall inside
    open_step: int
    deadline_step: int
    priority: float               # mission value of satisfying this request
    required_deliveries: int = 1  # k
    revisit_steps: int = 0        # 0 = one-shot; >0 = wants periodic refresh

    delivered_steps: list = field(default_factory=list)

    # ── status ───────────────────────────────────────────────────────────
    def is_open(self, step: int) -> bool:
        return self.open_step <= step <= self.deadline_step

    def satisfied(self, step: int) -> bool:
        """True when the request no longer needs another observation.

        A revisit request falls back open once its newest delivery ages past
        the revisit interval, which is what makes long-running monitoring
        tasks generate repeated, legitimate coordination.
        """
        if len(self.delivered_steps) < self.required_deliveries:
            return False
        if self.revisit_steps <= 0:
            return True
        return (step - max(self.delivered_steps)) < self.revisit_steps

    def outstanding(self, step: int) -> bool:
        """Open, in time, and still wanting an observation."""
        return self.is_open(step) and not self.satisfied(step)

    def record_delivery(self, step: int) -> None:
        """Only successful deliveries reach here."""
        self.delivered_steps.append(step)


class DemandModel:
    """Generates and tracks the active request population for one episode."""

    def __init__(
        self,
        rng,
        location_fn,
        n_requests=60,
        footprint_deg=2.0,
        deadline_steps=(120, 600),
        priority_choices=(10.0, 30.0, 80.0, 100.0),
        required_deliveries=(1, 1, 1, 2),
        revisit_steps=(0, 0, 0, 240),
        cluster_fraction=0.5,
        cluster_sigma_deg=6.0,
        lat_limit=82.0,
        arrival_rate=0.0,
    ):
        """
        n_requests        active requests seeded at episode start
        footprint_deg     angular radius a sensor must fall within to serve it
        cluster_fraction  share of requests drawn near an existing one, which
                          is what real tasking looks like: demand concentrates
                          on regions of interest rather than spreading evenly
        arrival_rate      expected new requests per step (0 = fixed population)
        lat_limit         requests are not placed above this latitude, since a
                          polar orbit oversamples the poles and would otherwise
                          manufacture contention there
        """
        self.rng = rng
        self.location_fn = location_fn
        self.n_requests = int(n_requests)
        self.footprint_deg = float(footprint_deg)
        self.deadline_steps = deadline_steps
        self.priority_choices = priority_choices
        self.required_deliveries = required_deliveries
        self.revisit_steps = revisit_steps
        self.cluster_fraction = float(cluster_fraction)
        self.cluster_sigma_deg = float(cluster_sigma_deg)
        self.lat_limit = float(lat_limit)
        self.arrival_rate = float(arrival_rate)

        self._next_id = 0
        self.requests: dict[int, Request] = {}
        self.stats = {"generated": 0, "satisfied": 0, "expired": 0}

    # ── generation ───────────────────────────────────────────────────────
    def reset(self, step=0):
        self._next_id = 0
        self.requests = {}
        self.stats = {"generated": 0, "satisfied": 0, "expired": 0}
        for _ in range(self.n_requests):
            self._spawn(step)

    def _spawn(self, step):
        if self.requests and self.rng.random() < self.cluster_fraction:
            anchor = self.requests[self.rng.choice(list(self.requests))]
            lat = float(anchor.lat + self.rng.normal(0.0, self.cluster_sigma_deg))
            lon = float(anchor.lon + self.rng.normal(0.0, self.cluster_sigma_deg))
        else:
            # Uniform on the sphere within the latitude limit, so requests are
            # not artificially concentrated near the poles.
            u = self.rng.uniform(-1.0, 1.0)
            lat = float(np.degrees(np.arcsin(u)))
            lon = float(self.rng.uniform(-180.0, 180.0))

        lat = float(max(-self.lat_limit, min(self.lat_limit, lat)))
        lon = ((lon + 180.0) % 360.0) - 180.0

        lo, hi = self.deadline_steps
        request = Request(
            request_id=self._next_id,
            lat=lat, lon=lon,
            location_id=self.location_fn(lat, lon),
            footprint_deg=self.footprint_deg,
            open_step=step,
            deadline_step=step + int(self.rng.integers(lo, hi + 1)),
            priority=float(self.rng.choice(self.priority_choices)),
            required_deliveries=int(self.rng.choice(self.required_deliveries)),
            revisit_steps=int(self.rng.choice(self.revisit_steps)),
        )
        self.requests[request.request_id] = request
        self._next_id += 1
        self.stats["generated"] += 1
        return request

    def step(self, step):
        """Retire finished requests and admit new arrivals."""
        for rid in [r for r, q in self.requests.items()
                    if step > q.deadline_step or (q.satisfied(step) and q.revisit_steps <= 0)]:
            self.stats["satisfied" if self.requests[rid].satisfied(step) else "expired"] += 1
            del self.requests[rid]

        if self.arrival_rate > 0:
            for _ in range(int(self.rng.poisson(self.arrival_rate))):
                self._spawn(step)
        else:
            while len(self.requests) < self.n_requests:
                self._spawn(step)

    # ── queries ──────────────────────────────────────────────────────────
    def visible_requests(self, lat, lon, step):
        """Outstanding requests whose footprint contains this ground point.

        Longitude separation is scaled by cos(lat) so the footprint stays
        circular on the ground rather than stretching toward the poles.
        """
        hits = []
        for request in self.requests.values():
            if not request.outstanding(step):
                continue
            dlat = lat - request.lat
            if abs(dlat) > request.footprint_deg:
                continue
            dlon = ((lon - request.lon + 180.0) % 360.0) - 180.0
            scale = max(np.cos(np.radians(0.5 * (lat + request.lat))), 0.05)
            if (dlat ** 2 + (dlon * scale) ** 2) <= request.footprint_deg ** 2:
                hits.append(request)
        return hits

    def best_visible(self, lat, lon, step):
        """Highest-priority outstanding request under this ground point."""
        hits = self.visible_requests(lat, lon, step)
        if not hits:
            return None
        return max(hits, key=lambda r: (r.priority, -r.deadline_step))

    def outstanding_count(self, step):
        return sum(1 for r in self.requests.values() if r.outstanding(step))

