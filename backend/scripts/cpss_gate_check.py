"""Run the served CPSS policy over a real fleet and report gate activity.

The question this answers is not "does the policy run" but "is each of the
three gates a decision factor at all". A gate that sits at a constant looks
perfectly healthy in a mean: the defect that motivated the corrected checkpoint
was two gates whose standard deviation was under 0.001 across three thousand
agent-steps, which no mean would have shown.

So each gate is reported with its spread, its range, how often it crossed its
own boundary, and — the only test that actually settles it — how many
transmit decisions change when the gate is forced from its value to 1.0. A gate
with zero counterfactual flips is not participating in the decision, whatever
its distribution looks like.

Usage:
    conda run -n satnet_v3 python -m scripts.cpss_gate_check --steps 720
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.services.container import build_services  # noqa: E402
from app.services.cpss import CpssRuntime, SchedulingRun  # noqa: E402

GATES = ("semantic", "channel", "coordination")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=720)
    parser.add_argument("--profile-id", default=None)
    parser.add_argument(
        "--start",
        default=None,
        help="ISO-8601 UTC epoch to start propagating from. Defaults to now.",
    )
    parser.add_argument("--output", default=None, help="Write the full report as JSON.")
    parser.add_argument(
        "--stress",
        action="store_true",
        help="Congested tasking: wider swath, clustered demand, tighter deadlines and a "
             "longer ISL range. The controlled regime in which sender election is common "
             "enough to measure — at natural workload contention is under 0.15%% of "
             "decisions, so g^N is correct to sit near 1.0 and rarely binds.",
    )
    return parser.parse_args()


def stress(settings):
    """The congested arm of the sender-election study.

    Coordination identifiability is decided jointly by constellation geometry,
    sensing footprint, mission demand and ground-segment capacity. This moves
    the three axes the operator controls, leaving target identity and the
    policy untouched, so any change in g^N is a change in the problem rather
    than in the measurement.
    """
    return settings.model_copy(
        update={
            "cpss_demand_footprint_deg": 8.0,
            "cpss_demand_cluster_fraction": 0.9,
            "cpss_demand_cluster_sigma_deg": 4.0,
            "cpss_demand_deadline_min_steps": 90,
            "cpss_demand_deadline_max_steps": 300,
            "cpss_isl_range_km": 9000.0,
        }
    )


def counterfactual_flips(run: SchedulingRun, samples: list[dict[str, np.ndarray]]) -> dict[str, int]:
    """How many transmit decisions each gate is actually responsible for.

    The served rule is a threshold on the log of the gate product, so forcing
    one gate to 1.0 and re-thresholding says exactly how many decisions that
    gate carried. This is the measurement that separates a gate which varies
    from a gate which matters.
    """
    runtime = run.runtime
    actor = runtime._actor
    torch = runtime._torch
    if actor is None or torch is None:
        return {}
    log_tau = float(actor.log_tau.detach().cpu())
    temperature = max(0.05, float(actor.log_product_temperature.detach().cpu()))

    flips = {key: 0 for key in GATES}
    for sample in samples:
        values = {key: np.clip(sample[key], 1e-6, 1.0) for key in GATES}
        visible = sample["visible"]
        base_score = sum(np.log(values[key]) for key in GATES)
        base = (base_score - log_tau) / temperature
        base_decision = (1.0 / (1.0 + np.exp(-base))) * visible > 0.5
        for key in GATES:
            forced = base_score - np.log(values[key])  # gate forced to 1.0
            logit = (forced - log_tau) / temperature
            decision = (1.0 / (1.0 + np.exp(-logit))) * visible > 0.5
            flips[key] += int(np.count_nonzero(decision != base_decision))
    return flips


def main() -> int:
    args = parse_args()
    settings = Settings.from_env()
    services = build_services(settings)
    if args.stress:
        settings = stress(settings)
        print("[gate-check] regime          : stressed (congested tasking)")
    if services.fleet_seed_error:
        print(f"[gate-check] fleet seed: {services.fleet_seed_error}")

    profile_id = args.profile_id or settings.cpss_profile_id
    profile = services.profiles.get(profile_id)
    if profile is None:
        raise SystemExit(f"[gate-check] unknown profile '{profile_id}'")

    start = (
        datetime.fromisoformat(args.start).astimezone(timezone.utc)
        if args.start
        else datetime.now(timezone.utc)
    )

    runtime = CpssRuntime(settings)
    runtime.ensure_loaded()
    status = runtime.status
    print(f"[gate-check] checkpoint      : {Path(status.checkpoint).name}")
    print(f"[gate-check] schema          : {status.schema_version}")
    print(f"[gate-check] decision rule   : {status.decision_rule}")
    print(f"[gate-check] g^N source      : {status.coordination_source}")
    print(f"[gate-check] trained epochs  : {status.trained_epochs}")
    print(f"[gate-check] trainable params: {status.trainable_parameters:,}")

    run = SchedulingRun(runtime, profile, services.tle_store, max_steps=args.steps, start_time=start)
    print(
        f"[gate-check] fleet           : {len(run.tallies)} satellites, "
        f"{run.environment.n_ground_stations} ground stations"
    )
    for station in run.environment.stations:
        print(f"[gate-check]   station       : {station.name} "
              f"({station.latitude_deg:.2f}, {station.longitude_deg:.2f})")
    print(f"[gate-check] running {args.steps} steps of "
          f"{run.environment.step_seconds:.0f} s ...")

    samples: list[dict[str, np.ndarray]] = []
    for frame in run.frames():
        satellites = frame["satellites"]
        samples.append(
            {
                **{
                    key: np.array([entry["gates"][key] for entry in satellites], dtype=np.float64)
                    for key in GATES
                },
                "visible": np.array(
                    [1.0 if entry["visible"] else 0.0 for entry in satellites], dtype=np.float64
                ),
            }
        )
        if frame["step"] % 120 == 0:
            totals = frame["totals"]
            print(
                f"  step {frame['step']:>5}  tx={totals['transmissions']:>4}  "
                f"sense={totals['sense_count']:>6}  VoI={totals['total_voi']:>9.1f}  "
                f"decode={totals['decode_rate']:>5.1f}%  "
                f"contention={totals['contention_groups']:>4}"
            )

    report = run.report()
    flips = counterfactual_flips(run, samples)
    report["counterfactual_flips"] = flips

    totals = report["totals"]
    decisions = totals["steps"] * totals["fleet_size"]
    print("\n── gate activity ─────────────────────────────────────────────")
    print(f"{'gate':<14}{'mean':>9}{'std':>9}{'min':>9}{'max':>9}{'open%':>9}{'flips':>9}")
    for key in GATES:
        activity = totals["gate_activity"][key]
        print(
            f"{key:<14}{activity['mean']:>9.4f}{activity['std']:>9.4f}"
            f"{activity['min']:>9.4f}{activity['max']:>9.4f}"
            f"{activity['open_rate']:>9.2f}{flips.get(key, 0):>9}"
        )
    print(f"\ndecisions      : {decisions:,} agent-steps")
    for key in GATES:
        activity = totals["gate_activity"][key]
        verdict = (
            "LIVE — varies and changes decisions"
            if activity["active"] and flips.get(key, 0) > 0
            else "VARIES but changes no decision"
            if activity["active"]
            else "CONSTANT — not a decision factor"
        )
        print(f"  {key:<14}: {verdict}")

    print("\n── run ───────────────────────────────────────────────────────")
    print(f"steps            : {totals['steps']}")
    print(f"fleet            : {totals['fleet_size']} satellites, {totals['alive']} alive")
    print(f"sense / acquire  : {totals['sense_count']} / {totals['acquisitions']}")
    print(f"tx attempts      : {totals['tx_attempts']} "
          f"({totals['transmissions']} delivered, "
          f"{totals['decode_failures']} lost to fading, "
          f"{totals['empty_transmissions']} with an empty buffer)")
    print(f"decode rate      : {totals['decode_rate']}%")
    print(f"requests served  : {totals['requests_served']}  "
          f"(duplicates: {totals['duplicates']})")
    print(f"contention       : {totals['contention_groups']} groups, "
          f"{totals['contention_groups_isl_connected']} ISL-connected")
    print(f"total VoI        : {totals['total_voi']}")
    print(f"VoI / Wh active  : {totals['voi_per_joule']}")
    print(f"contacts/station : {json.dumps(totals['contacts_by_station'])}")
    print(f"demand           : {json.dumps(report['demand'])}")

    print("\n── per satellite ─────────────────────────────────────────────")
    print(f"{'satellite':<16}{'tx':>5}{'dec%':>7}{'served':>8}"
          f"{'g^S':>8}{'g^C':>8}{'g^N':>8}  stations")
    for entry in report["satellites"]:
        gates = entry["mean_gates"]
        print(
            f"{entry['name'][:15]:<16}{entry['transmissions']:>5}"
            f"{entry['decode_rate']:>7.1f}{entry['requests_served']:>8}"
            f"{gates['semantic']:>8.4f}{gates['channel']:>8.4f}{gates['coordination']:>8.4f}"
            f"  {','.join(entry['contacts_by_station']) or '-'}"
        )

    if args.output:
        destination = Path(args.output).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        print(f"\n[gate-check] wrote {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
