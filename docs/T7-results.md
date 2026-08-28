# T7 results — historical v2 dataset and retrained ranker

Run date: 2026-08-27.  T7 used the final two mission pairs only:

| satellite | station | NORAD | rows | passes |
|---|---|---:|---:|---:|
| ISS (ZARYA) | IAAI/KMITL | 25544 | 2,510 | 418 |
| SDGSAT-1 | Miyun | 49387 | 5,673 | 719 |
| **total** |  |  | **8,183** | **1,137** |

The dataset was sampled at 60 seconds from 2026-02-01 through 2026-08-20.
Space-Track `gp_history` supplied 732 ISS and 858 SDGSAT-1 element sets; each
row selected the latest epoch at or before its timestamp. The maximum selected
TLE age was 59.54 hours, below the 72-hour gate. Open-Meteo archive weather was
available for both stations. GFZ supplied 1,608 native 3-hour Kp/F10.7 records;
the resulting pass rows have F10.7 σ=23.80 SFU versus v1's 8.4 SFU.

The atmospheric components are kept separate. ISS ionospheric loss ranged from
0.46 to 13.96 dB (σ=2.69 dB); SDGSAT-1 remained below 0.045 dB. Every row
satisfies `l_atm_db = rain_attenuation_db + gas_attenuation_db +
ionospheric_loss_db` within floating-point tolerance.

## v2 chronological test result

| metric | v2 | v2 elevation baseline |
|---|---:|---:|
| nDCG | 0.9756 | 0.9774 |
| **nDCG − baseline** | **−0.0018** | — |
| Kendall τ | 0.8297 | — |
| ISS holdout Δ | −0.0042 | — |
| SDGSAT-1 holdout Δ | −0.0155 | — |

The chronological split is 909 training passes followed by 228 blind test
passes. This is not a like-for-like comparison with v1: v1 describes a
different retired mission and had a different roster. Its figures are retained
only as history, not as a performance baseline for v2. T8 rejected promotion of
the separate v2 artifact and selected the label-reframe direction; T7 did not
overwrite `backend/sat_xai_ranker.json`.

Artifacts:

- `backend/data/datasets/historical_multi_target_v2/historical_training_data.csv`
- `backend/data/datasets/historical_multi_target_v2/manifest.json`
- `backend/sat_xai_ranker_v2.json`
- `backend/sat_xai_ranker_v2.metadata.json`
- `backend/evaluation_report_v2.txt`
