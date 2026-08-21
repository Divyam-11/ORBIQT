# OrbiQT physics specification

This page is the one-page contract. For derivations, simplifications relative
to the ITU recommendations, numerical guards, worked examples, and the current
list of known physics defects, see
[PHYSICS_ONBOARDING.md](PHYSICS_ONBOARDING.md).

`backend/app/physics.py` is the canonical implementation of the deterministic
link budget. `backend/data_pipeline.py` delegates to it for dataset rows, and
`backend/app/services/linkbudget.py` delegates to it for serving. This keeps
training features and live pass calculations on the same equations.

## Equations

For slant range `d` in kilometres and frequency `f` in GHz:

```text
FSPL(dB) = 20 log10(d) + 20 log10(f) + 92.45
```

Rain attenuation uses the configured reference-frequency power law and a
latitude-adjusted rain-layer height. Gaseous attenuation scales with the
same frequency ratio and humidity. Both terms are divided by the sine of the
elevation angle, with a small lower bound to avoid a horizon singularity.

The SNR estimate is:

```text
SNR(dB) = EIRP - FSPL - atmospheric_loss + G/T + 228.6 - 10 log10(bandwidth)
```

`linkbudget.py` maps SNR to a physical MODCOD/bitrate estimate for payload
window and delivery-size displays. That estimate is not the learned ranking
score and is not used as a model feature.

## Ranker feature contract

The pairwise model receives exactly these seven columns, in this order:

```text
slant_range_km
elevation_deg
rain_rate_mmh
humidity
cloud_cover
f107_flux
k_index
```

`snr_db_physics`, `snr_db`, `fspl_db`, and other audit columns remain in the
historical CSV but are deliberately excluded from the ranker input. The
observed `snr_db` label includes seeded noise terms, so replay can compare
measured truth with independent model predictions.

## Provenance and fallback

Live simulation reports the rank source and model version in the response and
in `data_provenance`. Nominal weather and space-weather values are explicit
fallback inputs when no live feed is enabled. A missing or incompatible model
artifact is never silently presented as a learned result.
