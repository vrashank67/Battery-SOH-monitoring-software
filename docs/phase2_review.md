# CELLWISE — Phase 2 review notes

## Project objective

Develop a device that estimates capacity-based battery state of health from a short controlled discharge pulse.
The current deliverable is a software prototype. Physical pulse-to-SOH validation is pending.

## Completed in this phase

- Dataset loading and feature extraction.
- Linear Regression and Random Forest capacity estimation.
- Validation with battery groups separated where multiple cells are available.
- An interface and protocol for future ESP32 integration; bench validation is pending.

## Hardware status

Components have been acquired. ESP32 header soldering, circuit assembly and bench testing are pending.
No physical pulse-to-SOH accuracy has been established.

## Evidence from the active dataset

Source: NASA PCoE Battery Aging (ARC) - measured discharge cycles
Synthetic data: no
Usable data: 4 batteries, 636 cycles.
Validation: leave-one-battery-out (4 folds).

| Model | MAE (Ah) | RMSE (Ah) | R² |
|---|---:|---:|---:|
| Random Forest | 0.1158 | 0.1342 | 0.544 |
| Linear Regression | 0.2345 | 0.2507 | -0.593 |

Inputs: mean discharge voltage, minimum discharge voltage, mean current and maximum temperature.
Full discharge duration is excluded because it reveals capacity under constant current.
SOH (%) = estimated capacity (Ah) / rated capacity (Ah) × 100.

## What these results establish

The software estimates capacity retrospectively from full discharge summaries. The errors above belong to that task.
They do not establish rapid pulse-test accuracy. The same folds are used to compare models, so the winning model's score is exploratory rather than an independent final test.
A small number of batteries limits generalisation. Repeated cycles from one battery are not independent new batteries.
- Only 4 batteries: leave-one-out is the best available split, but the estimate of real-world accuracy is weak.

## Next phase: experimental validation

1. Solder the ESP32 headers, assemble the pulse rig and verify sensor calibration, timestamps and the actual load waveform.
2. Record pulse response and a reference full-discharge capacity for each cell at each ageing checkpoint.
3. Record cell chemistry, rating, state of charge, temperature, rest period and pulse settings.
4. Extract voltage step, apparent resistance and recovery features using a fixed protocol.
5. Train a pulse-specific model; keep every test of a battery in one split, and reserve unseen batteries for final evaluation.
6. Report MAE in Ah and SOH percentage points, repeatability and test duration under defined conditions.

## Suggested demonstration (3–4 minutes)

1. Open Project overview and state that Phase 2 delivers software evidence before hardware integration.
2. Open Dataset validation, compare the two models and explain why a whole battery is held out. Select a battery and cycle to explain one prediction.
3. Show the prepared hardware interface and explain which measurements the physical rig must collect.
4. End with the paired pulse/reference-capacity experiment planned for the next phase.

Before presenting, download the offline HTML review report from Project overview.
It includes interactive graphs, model results and the Phase 3 plan without requiring internet access.

## A concise opening statement

> Our proposed device will estimate battery state of health using a short electrical pulse. In Phase 2 we implemented the data pipeline, compared capacity models on an existing ageing dataset, and prepared the hardware communication interface. Hardware collection and validation of the pulse-to-SOH mapping are the next steps.

## References

- NASA Li-ion Battery Aging Datasets: https://data.nasa.gov/dataset/li-ion-battery-aging-datasets
- NASA PCoE repository: https://www.nasa.gov/intelligent-systems-division/discovery-and-systems-health/pcoe/pcoe-data-set-repository/

Capacity-based SOH describes charge storage. It does not certify a battery as safe for reuse.
