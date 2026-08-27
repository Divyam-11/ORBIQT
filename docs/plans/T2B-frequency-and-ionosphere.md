# T2B — Frequency-honest attenuation and the ionospheric term

**Blocks:** T5, T7. **Requires:** T2. **Estimate:** 5 hours.
**Research:** R4 — needs one cited formula, see step 2.

## Goal

Give F10.7 and Kp a **causal path to the link budget**, so that plumbing live
values into them (T5) does something.

Right now they have none. This is F6, and it is the finding that explains F5
more completely than the narrow training range does.

## The bug being fixed

The label is computed in `data_pipeline.py:1085-1094`:

```python
rain_loss, gas_loss = calculate_atmospheric_components(
    station.lat, station.lon, satellite_config.freq_ghz,
    altitude.degrees, rain, humidity, dataset_config.physics,
)
l_atm = rain_loss + gas_loss
physics_snr = calculate_snr(fspl, l_atm, link_config_by_station[station.id])
```

The inputs are `lat, lon, freq, elevation, rain, humidity`. That is all.
Meanwhile `FEATURES` in `app/services/ranker.py:15` is:

```python
("slant_range_km", "elevation_deg", "rain_rate_mmh", "humidity",
 "cloud_cover", "f107_flux", "k_index")
```

**`cloud_cover`, `f107_flux` and `k_index` are written into the CSV and never
enter the label computation.** `app/physics.py` contains no ionospheric term at
all. So the target is a closed-form function of the other four features plus
seeded Gaussian noise, and three features are pure noise **by construction**.

No amount of widening the training window fixes this. A model cannot learn a
relationship that was never encoded. This is why:

- `ndcg_minus_elevation_baseline` is negative (F5) — three noise features
  dilute a signal that is mostly elevation
- `_fallback_contributions` hardcodes both SHAP contributions to `0.0`
  (`app/services/legacy.py:146-147`) — someone already noticed the values were
  meaningless and papered over it

## Why this is now worth fixing rather than deleting

The earlier draft's option was "drop F10.7 and Kp; they're negligible at
Ku-band". **The roster change killed that argument.** ISS downlinks at
145.800 MHz, where ionospheric Faraday rotation and scintillation are the
*dominant* propagation effects — far larger than rain or gaseous absorption,
which are what the current model computes.

So the honest position is now the opposite of the earlier draft:

| | ISS @ 145.8 MHz | SDGSAT-1 @ 8212 MHz |
|---|---|---|
| rain attenuation | negligible | the dominant weather term |
| gaseous absorption | negligible | small but real |
| **ionospheric loss** | **dominant** | negligible |

A term that matters for one satellite and not the other is a **real, reportable
finding** and a much better capstone result than either plumbing a dead feature
or quietly deleting one.

---

## Step 1 — Make the rain and gas terms frequency-honest

`app/physics.py:55-66` scales everything off a single 12 GHz reference:

```python
frequency_ratio = float(freq_ghz) / float(physics.rain_reference_freq_ghz)  # 12.0
rain_frequency_scale = frequency_ratio**2
rain_specific = physics.rain_k * rain_rate**physics.rain_alpha * rain_frequency_scale
gas_loss = physics.gas_coefficient * frequency_ratio**physics.gas_frequency_exponent * ...
```

Sanity-check before changing anything — this scaling is **cruder than it looks
but not catastrophic** in X-band:

| | model at 8.212 GHz, R=10 mm/h | ITU-R P.838 reference |
|---|---|---|
| specific rain attenuation | ~0.12 dB/km | ~0.10 dB/km |

Same order. The 12 GHz reference was chosen when the roster was Ku-band, and it
degrades gracefully to X-band. **Do not rewrite the rain model in this task** —
record the comparison above as a limitation and move on. Widening scope here is
how this task fails.

What you *must* do is guard the extrapolation. At 145.8 MHz the ratio is
0.01215, so `rain_frequency_scale` is 1.5e-4 — effectively zero, which is
physically right. But the gas term uses `ratio**0.5`, which does **not** vanish:
it yields ~0.25 dB at 10° elevation and 80% humidity, against a true VHF
gaseous absorption of order 0.01 dB. Small in absolute terms, wrong in kind.

Add an explicit validity band to `PhysicsParameters` and apply it:

```python
rain_model_min_freq_ghz: float = 1.0    # below this, rain and gas attenuation are set to 0
```

Below 1 GHz, return `rain_loss = 0.0, gas_loss = 0.0` and let the ionospheric
term (step 2) carry the atmosphere. Cite the band limit in a comment; do not
leave it as a bare magic number.

## Step 2 — Add the ionospheric term

This is the substance of the task. Add to `app/physics.py`:

```python
def calculate_ionospheric_loss(
    freq_ghz: float,
    elevation_angle: float,
    f107_flux: float,
    k_index: float,
    physics: PhysicsParameters,
) -> float:
    """Ionospheric loss in dB: Faraday-rotation polarization mismatch plus
    a scintillation allowance. Scales as 1/f^2, so it is negligible above
    roughly 1 GHz and dominant at VHF."""
```

**Research needed before writing this — R4's remaining item.** You need one
cited formula, not an invented one. The shape is well established:

- **TEC from F10.7.** A linear or mildly nonlinear map from solar flux to
  vertical TEC. ITU-R P.531 is the standard reference; a simpler published
  regression is acceptable for a capstone *if cited*.
- **Slant TEC** from vertical TEC via the obliquity factor at the ionospheric
  pierce point — this is where `elevation_angle` enters, and it is why low
  elevation passes suffer more.
- **Faraday rotation** `Ω ∝ TEC / f²`, then polarization mismatch loss
  `−20·log10(|cos Ω|)`, clamped to a sane maximum so a near-90° rotation does
  not produce infinite loss.
- **Scintillation allowance from Kp**, as a step-wise band lookup. Kp is a
  banded index — **do not linearly interpolate across bands**.

Record the chosen source in `00-RESEARCH.md` R4 and in a docstring. **If you
cannot find a citable formula, stop and ask.** An invented ionospheric model is
worse than no ionospheric model, because it would manufacture exactly the false
confidence this whole plan exists to remove.

Wire it into `calculate_atmospheric_components`' callers so `l_atm` becomes
`rain_loss + gas_loss + iono_loss`. Keep the three components separate in the
returned dict — T6 renders them and the report needs them apart.

**Do not apply the ionospheric term to `cloud_cover`.** Cloud cover still has no
causal path after this task, and that is fine — see step 4.

## Step 3 — Verify the term behaves per band

Before touching the dataset, check the physics in isolation:

```bash
cd backend && python -c "
from app.physics import calculate_ionospheric_loss, DEFAULT_PHYSICS as P
for f in (0.1458, 8.212):
    for el in (10, 45, 90):
        lo = calculate_ionospheric_loss(f, el, 103.0, 2.0, P)
        hi = calculate_ionospheric_loss(f, el, 200.0, 7.0, P)
        print(f'{f:7.4f} GHz  el={el:2d}  quiet={lo:7.3f} dB  active={hi:7.3f} dB')
"
```

**Gates:**

- at 8.212 GHz, loss is < 0.05 dB in every case — negligible, as it should be
- at 0.1458 GHz, loss is a substantial fraction of a dB or more, and **grows as
  elevation falls** and as F10.7/Kp rise
- the ratio between 145.8 MHz and 8.212 GHz is roughly `(8212/145.8)² ≈ 3200`
- nothing returns `inf` or `nan` at any elevation down to 5°

If the VHF number is not materially larger than the X-band number, the `1/f²`
scaling is not wired and step 2 is not done.

## Step 4 — Settle `cloud_cover`

`cloud_cover` has no causal path to the label and, unlike F10.7 and Kp, no
physical mechanism is being added for it. Cloud attenuation at both 145.8 MHz
and 8.212 GHz is genuinely negligible; it matters at Ka-band and above.

**Remove it from `FEATURES`.** Keep the column in the dataset CSV — it is cheap,
auditable, and a future label framing may want it.

- remove `"cloud_cover"` from `FEATURES` in `app/services/ranker.py:15`
- remove it from `FEATURE_META` in `frontend/src/lib/analytics/derivations.ts`
- update the `test_feature_contract.py` parametrised list written in T0

Write the justification down: *"cloud_cover was removed because it is
physically negligible at both operating frequencies and had no causal path to
the label."* That sentence is a stronger result than a plumbed feature that
does nothing.

Note the ordering consequence: `FEATURES` changing means the on-disk model's
declared feature list will no longer match, and `RankerConfigurationError` will
fire (`ranker.py:53`). That is **expected and already handled** — T2 step 7
pauses the ranker anyway. Make sure the mismatch produces the same
`ranker_status` path and not a 500.

---

## Verification

```bash
cd backend && python -m pytest tests/ -q --ignore=tests/test_feature_contract.py
```

New tests at `backend/tests/test_ionospheric_loss.py`:

- VHF loss exceeds X-band loss by roughly three orders of magnitude at equal geometry
- loss increases monotonically as elevation decreases from 90° to 5°
- loss increases with F10.7 at fixed geometry
- Kp is held step-wise: `k_index` 2.0 and 2.3 land in the same band and give
  the same scintillation allowance
- below `rain_model_min_freq_ghz`, rain and gas losses are exactly `0.0`
- no input in the valid range produces `nan` or `inf`

End-to-end, with the server running:

```bash
curl -s -X POST localhost:8000/simulate-pass -H 'content-type: application/json' \
  -d '{"satellite_name":"ISS (ZARYA)"}' \
  | python -c "
import json,sys
r=json.load(sys.stdin)
m=r['pass_data'][0]
print('rain', m.get('rain_attenuation_db'))
print('gas ', m.get('gas_attenuation_db'))
print('iono', m.get('ionospheric_loss_db'))
"
```

For ISS, expect rain and gas at `0.0` and a non-zero ionospheric term. For
SDGSAT-1, expect the reverse. **That contrast is the deliverable of this task**
and belongs in the report as a figure.

## Do not

- Do not invent an ionospheric formula. Cite one or stop and ask.
- Do not rewrite the rain model to per-band ITU coefficients. Out of scope;
  record it under `## Observed, not fixed`.
- Do not linearly interpolate Kp across its bands.
- Do not retrain anything here. T7 is the next task and it owns the retrain;
  this task only makes the physics worth retraining on.
- Do not remove `f107_flux` or `k_index` — this task is what makes them real.

## Commit

```
T2B: add the ionospheric term so F10.7 and Kp affect the link budget, bound the rain model by band
```

## Observed, not fixed
