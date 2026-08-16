from datetime import timedelta

from app.config import Settings
from app.domain.models import Product
from app.ingest.satnogs import extract_snr_series
from app.main import create_app
from app.utils import utc_now


def test_end_to_end_plan_commitment_and_replay(tmp_path):
    app = create_app(Settings(database_path=str(tmp_path / "orbiqt.db"), live_weather_enabled=False, monte_carlo_trials=100))
    services = app.state.services
    now = utc_now()
    deadline = now + timedelta(hours=24)
    product = Product("PRD-test", "test product", 39634, 10_000_000, now, deadline, "critical", 0.8)
    services.products.save(product)
    contacts = services.contacts.ensure_horizon(now, deadline, ["SENTINEL-1A"], ["patiala"])
    assert contacts
    forecasts = services.forecaster.forecast_many(contacts)
    plan, confidence, _ = services.reliability.plan_with_confidence(
        [product], contacts, forecasts, services.contacts.stations(), now, deadline, "PLN-test"
    )
    plan.confidence = confidence
    services.plans.save(plan)
    commitments = services.commitments.publish(plan, [product])
    assert plan.allocations
    assert commitments
    replay = services.replay.replay_pass(plan.allocations[0].contact_id, plan.id, outage=True)
    assert replay["replan_requested"] is True
    assert replay["commitment_events"]


def test_snr_extractor_marks_low_quality_samples():
    waterfall = [[0, 0, 0, 10, 0, 0, 0], [0, 0, 0, 1, 0, 0, 0]]
    series = extract_snr_series(waterfall, expected_freq_hz=3, doppler_track_hz=[0, 0], bin_hz=1)
    assert series[0]["snr_db"] > 3
    assert series[1]["quality_flag"] != "good"

