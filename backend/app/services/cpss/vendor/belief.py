"""Request-aware satellite belief, and the acknowledgements that build it.

The previous coordination state was an age: `delivery_key -> last delivery
step`. That is enough to answer "has this been seen recently", which is why a
gate trained on it collapsed into reading back its own delivery age. It cannot
answer the question a tasked fleet actually faces:

    this request wants k deliveries, I believe c of them have landed, my
    information is d steps old and came to me second-hand — is sending this
    frame worth the joules?

So belief is a record, not a timestamp. Each record carries what the satellite
believes about one customer request, where that belief came from, and how much
it should be trusted.

Three properties are deliberate:

**Nothing here is an oracle.** A `BeliefRecord` is only ever created or revised
by an event the satellite genuinely experienced: its own delivery, an
acknowledgement from a station it was in contact with, or gossip from a peer
inside ISL range. Backhaul delay and ISL gaps therefore show up as belief error
and as lost value, which is what they cost a real fleet.

**Confidence decays.** Second-hand information is worth less than first-hand,
and old information is worth less than new. This matters because suppressing a
transmission on weak evidence is how a coordination gate destroys value: when
confidence is low the marginal-value estimate falls back on the prior, which
says transmit.

**Remaining deliveries, not novelty.** A request with k = 3 wants three frames.
A revisit request wants another one every `revisit_steps`. Both are ordinary
cases here, and neither is expressible as a freshness threshold.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass

# Where a belief came from, in decreasing authority. A satellite's own delivery
# is a fact; a station acknowledgement is a report from the party that would
# know; gossip is a peer's belief, which may itself be stale.
SOURCE_OWN = "own_delivery"
SOURCE_ACK = "ground_ack"
SOURCE_GOSSIP = "isl_gossip"

SOURCE_WEIGHT = {
    SOURCE_OWN: 1.00,
    SOURCE_ACK: 0.95,
    SOURCE_GOSSIP: 0.70,
}
SOURCE_RANK = {SOURCE_OWN: 3, SOURCE_ACK: 2, SOURCE_GOSSIP: 1}

# Numeric encoding for the ISL field and for diagnostics.
SOURCE_CODE = {SOURCE_OWN: 1.0, SOURCE_ACK: 2.0, SOURCE_GOSSIP: 3.0}


def request_hash(request_id: int, location_id: int, bits: int = 64) -> int:
    """Collision-resistant identity for a request.

    The ISL schema carries `request_id` modulo 65536, which is exact for one
    episode's numbering but is not safe as a summary key: the hash-delta and
    Bloom summary modes hash across a whole fleet's ledgers, where a 16-bit
    space collides freely. Binding the location in as well means two requests
    must agree on both identity and place to collide.

    blake2b rather than the builtin `hash`, which is salted per process for
    bytes and so would differ between a satellite and the station it talks to.
    """
    packed = struct.pack("<qq", int(request_id), int(location_id))
    digest = hashlib.blake2b(packed, digest_size=8).digest()
    return int.from_bytes(digest, "little") & ((1 << bits) - 1)


@dataclass
class RequestAck:
    """A ground station's acknowledgement of a successfully decoded delivery.

    Issued only when a frame actually decoded: a transmission lost to fading
    leaves the request outstanding and produces no acknowledgement, so a
    satellite cannot mistake spent energy for delivered value.
    """

    request_id: int
    request_hash: int
    location_id: int
    delivered_count: int          # station's count for this request after it
    required_deliveries: int
    revisit_steps: int
    delivery_step: int            # when the frame landed
    issued_step: int              # when the station issued this acknowledgement
    station_id: int

    def nbytes(self) -> int:
        """Wire size of one acknowledgement: 7 x uint32 + 1 x uint64 hash."""
        return 7 * 4 + 8


@dataclass
class BeliefRecord:
    """One satellite's belief about one request."""

    request_id: int
    request_hash: int
    location_id: int

    # What the satellite believes about progress.
    delivered_count: int = 0
    required_deliveries: int = 1
    revisit_steps: int = 0
    last_delivery_step: int | None = None

    # Provenance of that belief.
    last_update_step: int = 0
    source: str = SOURCE_GOSSIP
    message_age: int = 0          # staleness of the report when it arrived

    def remaining(self, step: int) -> int:
        """Believed number of further deliveries this request still wants.

        A one-shot request wants `required - delivered`. A revisit request that
        has met its quota wants nothing until the revisit interval lapses, at
        which point it wants one again — which is how a monitoring task keeps
        generating legitimate work instead of closing forever.
        """
        short = int(self.required_deliveries) - int(self.delivered_count)
        if short > 0:
            return short
        if self.revisit_steps <= 0 or self.last_delivery_step is None:
            return 0
        if (step - self.last_delivery_step) >= self.revisit_steps:
            return 1
        return 0

    def believed_outstanding(self, step: int) -> bool:
        return self.remaining(step) > 0

    def staleness(self, step: int) -> int:
        """Total age of the evidence: time held, plus its age on arrival."""
        return max(0, int(step) - int(self.last_update_step)) + max(0, int(self.message_age))

    def confidence(self, step: int, tau: float = 60.0) -> float:
        """How much this belief should be trusted, in [0, 1].

        Falls with the age of the evidence and with the number of hands it
        passed through. A satellite that has heard nothing recently, or only
        heard it from a peer, should not be suppressing transmissions on it.
        """
        weight = SOURCE_WEIGHT.get(self.source, 0.5)
        if tau <= 0:
            return float(weight)
        decay = 2.718281828459045 ** (-self.staleness(step) / float(tau))
        return float(min(1.0, max(0.0, weight * decay)))

    def as_features(self, step: int, tau: float = 60.0,
                    horizon: float = 60.0) -> list:
        """Normalised view for a policy. No raw identifiers, no oracle."""
        return [
            float(min(1.0, self.delivered_count / max(1.0, self.required_deliveries))),
            float(min(1.0, self.remaining(step) / max(1.0, self.required_deliveries))),
            float(min(1.0, self.staleness(step) / max(1.0, horizon))),
            float(self.confidence(step, tau)),
            float(SOURCE_CODE.get(self.source, 0.0) / 3.0),
            float(1.0 if self.revisit_steps > 0 else 0.0),
        ]


N_BELIEF_FEATURES = 6


class BeliefStore:
    """Every request one satellite believes something about.

    Merging is monotone in evidence: a report that claims more deliveries, or
    the same number more recently, replaces what is held; a weaker or older
    report does not. Without that a satellite oscillates as gossip of differing
    vintages arrives, and the gate learns to distrust the channel entirely.
    """

    def __init__(self, confidence_tau: float = 60.0, horizon_steps: int = 60):
        self.confidence_tau = float(confidence_tau)
        self.horizon_steps = int(horizon_steps)
        self.records: dict[int, BeliefRecord] = {}
        # Diagnostics: how each record's current content arrived.
        self.updates = {SOURCE_OWN: 0, SOURCE_ACK: 0, SOURCE_GOSSIP: 0}
        self.rejected_stale = 0

    # ── ingestion ────────────────────────────────────────────────────────
    def _merge(self, incoming: BeliefRecord) -> bool:
        """Adopt `incoming` if it is better evidence. Returns whether it won."""
        held = self.records.get(incoming.request_id)
        if held is None:
            self.records[incoming.request_id] = incoming
            self.updates[incoming.source] = self.updates.get(incoming.source, 0) + 1
            return True

        better = (
            incoming.delivered_count > held.delivered_count
            or (incoming.delivered_count == held.delivered_count
                and (incoming.last_delivery_step or -1) > (held.last_delivery_step or -1))
            or (incoming.delivered_count == held.delivered_count
                and (incoming.last_delivery_step or -1) == (held.last_delivery_step or -1)
                and SOURCE_RANK.get(incoming.source, 0) > SOURCE_RANK.get(held.source, 0))
        )
        if not better:
            self.rejected_stale += 1
            return False

        self.records[incoming.request_id] = incoming
        self.updates[incoming.source] = self.updates.get(incoming.source, 0) + 1
        return True

    def record_own_delivery(self, request_id, location_id, step,
                            required_deliveries=1, revisit_steps=0):
        """First-hand: this satellite's frame decoded at a station."""
        held = self.records.get(request_id)
        count = (held.delivered_count if held else 0) + 1
        return self._merge(BeliefRecord(
            request_id=int(request_id),
            request_hash=request_hash(request_id, location_id),
            location_id=int(location_id),
            delivered_count=int(count),
            required_deliveries=int(required_deliveries),
            revisit_steps=int(revisit_steps),
            last_delivery_step=int(step),
            last_update_step=int(step),
            source=SOURCE_OWN,
            message_age=0,
        ))

    def apply_ack(self, ack: RequestAck, step: int) -> bool:
        """Second-hand but authoritative: a station reported its own count."""
        return self._merge(BeliefRecord(
            request_id=int(ack.request_id),
            request_hash=int(ack.request_hash),
            location_id=int(ack.location_id),
            delivered_count=int(ack.delivered_count),
            required_deliveries=int(ack.required_deliveries),
            revisit_steps=int(ack.revisit_steps),
            last_delivery_step=int(ack.delivery_step),
            last_update_step=int(step),
            source=SOURCE_ACK,
            message_age=max(0, int(step) - int(ack.issued_step)),
        ))

    def apply_gossip(self, record: BeliefRecord, step: int, link_age: int = 1) -> bool:
        """A peer's belief, which is itself only as good as its own evidence."""
        return self._merge(BeliefRecord(
            request_id=int(record.request_id),
            request_hash=int(record.request_hash),
            location_id=int(record.location_id),
            delivered_count=int(record.delivered_count),
            required_deliveries=int(record.required_deliveries),
            revisit_steps=int(record.revisit_steps),
            last_delivery_step=record.last_delivery_step,
            last_update_step=int(step),
            source=SOURCE_GOSSIP,
            message_age=int(record.staleness(step)) + int(link_age),
        ))

    def learn_tasking(self, request_id, location_id, step,
                      required_deliveries=1, revisit_steps=0):
        """Register a request this satellite has just acquired.

        The customer's k and revisit interval are published tasking, so a
        satellite that images a request knows what the request wants. It knows
        nothing yet about how much of it is already done, which is the part
        that has to be learned over a link.
        """
        if request_id in self.records:
            return False
        self.records[int(request_id)] = BeliefRecord(
            request_id=int(request_id),
            request_hash=request_hash(request_id, location_id),
            location_id=int(location_id),
            delivered_count=0,
            required_deliveries=int(required_deliveries),
            revisit_steps=int(revisit_steps),
            last_delivery_step=None,
            last_update_step=int(step),
            source=SOURCE_OWN,     # first-hand knowledge of the tasking itself
            message_age=0,
        )
        return True

    # ── queries ──────────────────────────────────────────────────────────
    def get(self, request_id):
        return self.records.get(request_id)

    def prune(self, step: int, max_age: int):
        for rid in [r for r, b in self.records.items()
                    if (step - b.last_update_step) > max_age]:
            del self.records[rid]

    def features(self, request_id, step):
        record = self.records.get(request_id)
        if record is None:
            # Nothing known. Zero progress, full remaining, no confidence — so
            # a policy reading this sees "I have no evidence", not "delivered".
            return [0.0, 1.0, 1.0, 0.0, 0.0, 0.0]
        return record.as_features(step, self.confidence_tau, self.horizon_steps)

    def nbytes_full_ledger(self) -> int:
        """Cost of advertising the whole ledger, for the summary-mode study."""
        return len(self.records) * (7 * 4 + 8)

    def __len__(self):
        return len(self.records)


def marginal_value(record, rank: int, step: int, tau: float = 60.0,
                   prior: float = 1.0) -> float:
    """P(this transmission adds useful ground value | belief).

    `rank` is how many peers this satellite believes will deliver the same
    request before it does, taken from their advertised intent and priority.
    The transmission is useful when it falls inside the request's remaining
    quota, i.e. when `rank < remaining`. That is what generalises the old
    novelty test to k > 1: with three deliveries still wanted, the top three
    contenders are all useful and only the fourth is waste.

    The estimate is then mixed toward `prior` by how much the belief deserves
    to be trusted. The asymmetry is deliberate. Suppressing a genuinely novel
    frame costs the mission the whole observation; sending a redundant one
    costs a few joules. So an unconfident satellite transmits.
    """
    if record is None:
        return float(prior)
    remaining = record.remaining(step)
    useful = 1.0 if rank < remaining else 0.0
    confidence = record.confidence(step, tau)
    return float(confidence * useful + (1.0 - confidence) * prior)


# ── communication summaries ──────────────────────────────────────────────
#
# Advertising a whole ledger every step costs O(N^2 * |ledger|) both in wire
# bytes and in simulation time, and no real fleet does it. Three modes are
# compared, and the interesting axis is not bytes alone but what each one gets
# wrong: a cheaper summary buys its saving with false suppression.

SUMMARY_MODES = ("full", "delta", "bloom")


class BloomFilter:
    """Fixed-size membership summary of the requests a satellite believes done.

    A hit is "probably already satisfied", a miss is "certainly not known to be
    satisfied". So the filter can only ever cause false *suppression*, never a
    missed duplicate — the error lands on the expensive side, which is why the
    false-suppression rate has to be reported alongside the byte saving rather
    than instead of it.

    The k indices are cut out of one 64-bit request hash rather than computed
    with k separate hash functions; for m well under 2^13 the slices are
    independent enough and it costs one digest instead of k.
    """

    __slots__ = ("bits", "n_hashes", "_words", "n_added")

    def __init__(self, bits: int = 4096, n_hashes: int = 3):
        self.bits = int(bits)
        self.n_hashes = int(n_hashes)
        self._words = bytearray((self.bits + 7) // 8)
        self.n_added = 0

    def _indices(self, digest: int):
        for i in range(self.n_hashes):
            yield (digest >> (i * 13)) % self.bits

    def add(self, digest: int) -> None:
        for bit in self._indices(digest):
            self._words[bit >> 3] |= 1 << (bit & 7)
        self.n_added += 1

    def __contains__(self, digest: int) -> bool:
        return all(self._words[b >> 3] & (1 << (b & 7)) for b in self._indices(digest))

    def nbytes(self) -> int:
        return len(self._words)

    def expected_fp_rate(self) -> float:
        """(1 - e^(-kn/m))^k — the analytic false-positive rate."""
        if self.n_added == 0:
            return 0.0
        k, n, m = self.n_hashes, self.n_added, self.bits
        return float((1.0 - 2.718281828459045 ** (-k * n / m)) ** k)


# Wire sizes, so the byte counts below are stated rather than assumed.
BYTES_FULL_RECORD = 7 * 4 + 8     # every field of a belief record
BYTES_DELTA_ENTRY = 8 + 4 + 4     # request hash, believed count, delivery step
