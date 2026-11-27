# CELLWISE — Phase 2 review notes

## Project objective

Develop a device that estimates capacity-based battery state of health from a short controlled discharge pulse.
The dashboard evaluates capacity estimation using full-discharge summaries.

## Analysis method

- Dataset loading and feature extraction.
- Linear Regression and Random Forest capacity estimation.
- Validation with battery groups separated where multiple cells are available.
- Capacity-based SOH calculated relative to rated capacity.

## Evidence from the active dataset

Source: NASA PCoE Battery Aging (ARC) - measured discharge cycles
Synthetic data: no
Usable data: 4 batteries, 636 cycles.
Validation: leave-one-battery-out (4 folds).

| Model | MAE (Ah) | RMSE (Ah) | R² |
|---|---:|---:|---:|
| Random Forest | 0.1158 | 0.1342 | 0.544 |
| Linear Regression | 0.2345 | 0.2507 | -0.593 |

Inputs: mean discharge voltage, minimum discharge voltage, mean discharge current, maximum temperature.
Full discharge duration is excluded because it reveals capacity under constant current.
SOH (%) = estimated capacity (Ah) / rated capacity (Ah) × 100.

## What these results establish

The software estimates capacity retrospectively from full discharge summaries. The errors above belong to that task.
They do not establish rapid pulse-test accuracy. The same folds are used to compare models, so the winning model's score is exploratory rather than an independent final test.
A small number of batteries limits generalisation. Repeated cycles from one battery are not independent new batteries.
- Only 4 batteries: leave-one-out is the best available split, but the estimate of real-world accuracy is weak.

## Suggested demonstration (3–4 minutes)

1. Open Project overview and explain the objective and analysis method.
2. Open Dataset validation, compare the two models and explain why a whole battery is held out.
3. Select a battery and cycle, then compare the measured and predicted capacity.
4. Explain the model error and the difference between full-discharge and pulse measurements.

## A concise opening statement

> Our proposed device will estimate battery state of health using a short electrical pulse. This dashboard compares capacity models on an existing ageing dataset using full-discharge summaries. Its held-out predictions evaluate that dataset task, rather than short-pulse accuracy.

## References

- NASA Li-ion Battery Aging Datasets: https://data.nasa.gov/dataset/li-ion-battery-aging-datasets
- NASA PCoE repository: https://www.nasa.gov/intelligent-systems-division/discovery-and-systems-health/pcoe/pcoe-data-set-repository/

Capacity-based SOH describes charge storage. It does not certify a battery as safe for reuse.
