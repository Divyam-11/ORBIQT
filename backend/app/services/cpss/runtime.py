"""Lazy loading and execution of the trained CPSS scheduling policy.

Loading the policy pulls in torch and a frozen ResNet-18 backbone, which takes
a few seconds and is not needed by any other part of the service. The runtime
therefore loads on first use, publishes a warm-up state the API can report
while that happens, and degrades to an error state rather than preventing the
application from starting.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from ...config import Settings
from .environment import (
    FleetMember,
    FleetSchedulingEnvironment,
    GroundStation,
    ISL_MESSAGE_DIM,
    PowerModel,
    TileGrid,
)

VENDOR_DIR = Path(__file__).resolve().parent / "vendor"

# Warm-up phases surfaced to the client so the page can narrate real progress.
PHASE_IDLE = "idle"
PHASE_LOADING = "loading"
PHASE_READY = "ready"
PHASE_ERROR = "error"


@dataclass
class RuntimeStatus:
    phase: str = PHASE_IDLE
    detail: str = "Policy has not been requested yet."
    error: str | None = None
    checkpoint: str = ""
    device: str = ""
    loaded_at: datetime | None = None
    load_seconds: float | None = None
    parameters: int | None = None
    trainable_parameters: int | None = None
    gate_temperatures: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "detail": self.detail,
            "error": self.error,
            "checkpoint": self.checkpoint,
            "device": self.device,
            "loaded_at": self.loaded_at.isoformat() if self.loaded_at else None,
            "load_seconds": self.load_seconds,
            "parameters": self.parameters,
            "trainable_parameters": self.trainable_parameters,
            "gate_temperatures": self.gate_temperatures,
        }


class CpssRuntime:
    """Owns the trained actor and turns fleet state into gated decisions."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.status = RuntimeStatus(
            checkpoint=settings.cpss_checkpoint_path,
            device=settings.cpss_device,
        )
        self._actor: Any = None
        self._torch: Any = None
        self._grid: TileGrid | None = None
        self._lock = threading.Lock()

    # ── availability ─────────────────────────────────────────────────────
    @property
    def is_ready(self) -> bool:
        return self._actor is not None and self.status.phase == PHASE_READY

    def describe(self) -> dict[str, Any]:
        payload = self.status.as_dict()
        payload["grid"] = (
            {"bins": self._grid.num_bins, "mission": self._grid.mission}
            if self._grid is not None
            else None
        )
        return payload

    # ── loading ──────────────────────────────────────────────────────────
    def ensure_loaded(self) -> None:
        """Load the policy once; concurrent callers wait for the same load."""
        if self.is_ready:
            return
        with self._lock:
            if self.is_ready:
                return
            if self.status.phase == PHASE_ERROR:
                # Retry a previously failed load; the cause may have been fixed.
                self.status.error = None
            self.status.phase = PHASE_LOADING
            self.status.detail = "Loading value-of-information grid and policy weights."
            started = time.perf_counter()
            try:
                self._load()
            except Exception as error:
                self.status.phase = PHASE_ERROR
                self.status.error = str(error)
                self.status.detail = "The scheduling policy could not be loaded."
                self._actor = None
                raise
            elapsed = time.perf_counter() - started
            self.status.phase = PHASE_READY
            self.status.error = None
            self.status.detail = "Scheduling policy resident and ready."
            self.status.loaded_at = datetime.now(timezone.utc)
            self.status.load_seconds = round(elapsed, 3)

    def _load(self) -> None:
        checkpoint = Path(self.settings.cpss_checkpoint_path)
        if not checkpoint.is_file():
            raise FileNotFoundError(f"CPSS checkpoint not found at {checkpoint}")

        self._grid = TileGrid(self.settings.cpss_bins_path)

        # The vendored research modules import each other by bare module name.
        if str(VENDOR_DIR) not in sys.path:
            sys.path.insert(0, str(VENDOR_DIR))

        # torch bundles its own OpenMP runtime. When a BLAS-linked module such
        # as numpy (pulled in here by skyfield) is imported first, macOS ends up
        # with two OpenMP runtimes in the process and torch's thread pool can
        # deadlock inside a tensor copy while loading weights. Pinning the pool
        # size before torch initialises avoids that, and costs nothing: the
        # per-step batch is one row per satellite.
        threads = str(max(1, int(self.settings.cpss_torch_threads)))
        os.environ.setdefault("OMP_NUM_THREADS", threads)
        os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

        import torch  # imported lazily: heavy, and optional for the rest of the API

        torch.set_num_threads(int(threads))

        from cpss_agent import load_cpss_actor  # type: ignore[import-not-found]

        self._torch = torch
        device = torch.device(self.settings.cpss_device)
        actor = load_cpss_actor(
            str(checkpoint),
            device,
            horizon=self.settings.cpss_channel_horizon,
        )
        actor.eval()
        self._actor = actor

        # Total resident weights include the frozen ResNet-18 backbone; the
        # learned scheduler is only the trainable subset, which is the figure
        # the published parameter comparison refers to.
        self.status.parameters = int(sum(p.numel() for p in actor.parameters()))
        self.status.trainable_parameters = int(
            sum(p.numel() for p in actor.parameters() if p.requires_grad)
        )
        self.status.gate_temperatures = {
            "semantic": float(getattr(actor.policy.gate, "tau", 0.0)),
            "channel": float(getattr(actor.channel_gate, "tau", 0.0)),
            "coordination": float(getattr(actor.coord_gate, "tau", 0.0)),
        }

    # ── environment construction ─────────────────────────────────────────
    def build_environment(
        self,
        members: Sequence[FleetMember],
        station: GroundStation,
        start_time: datetime | None = None,
    ) -> FleetSchedulingEnvironment:
        self.ensure_loaded()
        assert self._grid is not None  # ensure_loaded populates the grid
        settings = self.settings
        power = PowerModel(
            battery_max_wh=settings.cpss_battery_max_wh,
            bus_w=settings.cpss_power_bus_w,
            sensor_w=settings.cpss_power_sensor_w,
            imager_w=settings.cpss_power_imager_w,
            transmit_w=settings.cpss_power_tx_w,
            solar_w=settings.cpss_power_solar_w,
            kill_wh=settings.cpss_battery_kill_wh,
        )
        return FleetSchedulingEnvironment(
            members=members,
            station=station,
            grid=self._grid,
            power=power,
            step_seconds=settings.cpss_step_seconds,
            isl_range_km=settings.cpss_isl_range_km,
            max_neighbors=settings.cpss_max_neighbors,
            elevation_threshold_deg=settings.cpss_gs_elevation_deg,
            start_time=start_time,
        )

    # ── inference ────────────────────────────────────────────────────────
    def decide(
        self, environment: FleetSchedulingEnvironment
    ) -> tuple[list[dict[str, Any]], np.ndarray]:
        """Run the policy over the whole fleet for the current step.

        Returns one gate record per satellite plus the ISL messages the agents
        chose to broadcast.
        """
        self.ensure_loaded()
        torch = self._torch
        actor = self._actor
        if torch is None or actor is None:
            raise RuntimeError("CPSS policy is not loaded")

        images, telemetry, neighbours = environment.observations()
        device = torch.device(self.settings.cpss_device)

        with torch.no_grad():
            action, _, _, gates = actor(
                torch.as_tensor(images, dtype=torch.float32, device=device),
                torch.as_tensor(telemetry, dtype=torch.float32, device=device),
                torch.as_tensor(neighbours, dtype=torch.float32, device=device),
                deterministic=True,
                hard_gates=False,
            )

        action_array = action.detach().cpu().numpy()

        def column(key: str) -> np.ndarray:
            value = gates.get(key)
            if value is None:
                return np.zeros(len(environment.members), dtype=np.float32)
            return np.asarray(value.detach().cpu(), dtype=np.float32).reshape(-1)

        semantic = column("p_semantic")
        channel = column("p_channel")
        coordination = column("p_coord")
        transmit = column("p_transmit")
        leader = column("is_leader_raw")
        sense_probability = column("p_sense")
        transmit_probability = column("p_tx")
        sense_action = column("a_sense")
        transmit_action = column("a_tx")

        records = [
            {
                "p_semantic": float(semantic[index]),
                "p_channel": float(channel[index]),
                "p_coordination": float(coordination[index]),
                "p_transmit": float(transmit[index]),
                "p_sense_head": float(sense_probability[index]),
                "p_tx_head": float(transmit_probability[index]),
                "is_leader": bool(leader[index] > 0.5),
                "sense": bool(sense_action[index] > 0.5),
                "transmit": bool(transmit_action[index] > 0.5),
            }
            for index in range(len(environment.members))
        ]

        messages = action_array[:, 2 : 2 + ISL_MESSAGE_DIM].astype(np.float32)
        return records, messages
