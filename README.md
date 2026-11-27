# CELLWISE — Battery state of health estimation

A restrained Streamlit dashboard for a Phase 2 project review: software analysis
before physical hardware integration.

The proposed device will estimate capacity-based SOH from a short controlled
discharge pulse. The current model estimates capacity from **full discharge
summaries**. These are separate tasks; the existing dataset does not validate
the proposed rapid pulse test.

## Run the demonstration

Install Python 3.12 and Git, then open PowerShell and run:

```powershell
git clone https://github.com/vrashank67/Battery-SOH-monitoring-software.git
cd Battery-SOH-monitoring-software
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Open <http://localhost:8501>. On later runs, double-click `run_dashboard.cmd`.
Stop the server with Ctrl+C. Restart it after editing code; automatic reload is
disabled to avoid interrupting a future device connection.

You can also download the repository as a ZIP using **Code > Download ZIP** on
GitHub. Extract it, open PowerShell inside the extracted project folder, and
run the commands above starting with `py -3.12 -m venv .venv`.

The processed NASA data is included, so the dashboard does not need hardware
or a separate dataset download. To download the original MATLAB files for
inspection or reprocessing, optionally run:

```powershell
.\.venv\Scripts\python.exe scripts/fetch_nasa.py
```

## What to present

| Page | Purpose |
|---|---|
| Project overview | Objective, evidence, implemented components and pending work |
| Dataset validation | Two capacity models, held-out predictions, per-battery errors, data import and CSV export |
| Hardware interface | Future USB serial integration; real device measurements only |

The interface uses a light background, muted colours, flat cards and labelled
axes. There are no glowing effects, animated gauges or inferred health grades.

For a 3–4 minute review, show the overview, explain a held-out prediction and
its error, then show the prepared hardware interface. Finish with the paired
pulse/reference-capacity experiment needed for the next phase. Download the
review notes from the overview or read `docs/phase2_review.md`.

Before the evaluation, use **Download offline review report** on Project overview.
The HTML file includes the model comparison, interactive measured/predicted
capacity graphs and Phase 3 plan. Open it in a browser without internet, or use
the browser's Print command to save a PDF. In Dataset validation, select a
battery and a discharge cycle to explain the corresponding held-out prediction.

Current hardware status: components acquired; ESP32 header soldering, circuit
assembly and bench validation are pending.

## Dataset baseline

The bundled NASA PCoE subset contains B0005, B0006, B0007 and B0018: four cells,
636 discharge cycles and a documented rated capacity of 2 Ah.

Inputs: mean discharge voltage, minimum discharge voltage, mean discharge
current and maximum temperature. Target: measured capacity in Ah.

`SOH (%) = estimated capacity / rated capacity × 100`

Discharge duration is excluded by default because, under constant current,
current multiplied by full discharge time directly reveals capacity. An optional
leakage demonstration remains under the model notes.

Validation keeps whole batteries out of training (four leave-one-battery-out
folds). The bundled data produces approximately:

| Model | MAE (Ah) | RMSE (Ah) | R² |
|---|---:|---:|---:|
| Random Forest | 0.1158 | 0.1342 | 0.544 |
| Linear Regression | 0.2345 | 0.2507 | −0.593 |

The app computes its metrics; these rounded reference values are not constants
used by the UI. Model selection uses these same folds, so the winning score is
exploratory. Four batteries are too few to establish broad real-world accuracy.
A one-battery upload uses a random cycle split and is labelled as optimistic.

## Next phase: build the experimental link

1. Assemble the rig and verify sensors, timestamps and the actual load waveform.
2. Pair every pulse response with a reference full-discharge capacity measurement.
3. Record cell chemistry, rating, state of charge, temperature, rest time and pulse settings.
4. Extract pulse-specific voltage-step and recovery features with a fixed protocol.
5. Train a pulse-to-capacity model and reserve unseen batteries for final testing.
6. Report MAE in Ah and SOH percentage points, repeatability and test duration.

No experimental pulse accuracy or hardware completion is claimed in this phase.
Capacity-based SOH describes charge storage, not battery safety certification.

## Future hardware interface

`hardware.py` and `firmware/` retain the ESP32 JSON-lines interface for real
USB serial measurements. Completed tests show pulse measurements; the
full-discharge model is not applied to pulse data.

The firmware and host limits are placeholders until checked against the actual
cell and rig. The ESP32 is responsible for validating commands, controlling the
load and dropping it after communication timeout. This code has not been bench
validated as part of the hardware-free review.

## Files and checks

- `app.py`: dashboard sections, reports and data exploration.
- `data_loader.py`: NASA MATLAB parsing, summaries and uploaded datasets.
- `model.py`: Linear Regression, Random Forest and grouped validation.
- `hardware.py`, `firmware/`: future device integration.
- `docs/phase2_review.md`: presentation notes and validation results.

NASA sources: [Li-ion Battery Aging Datasets](https://data.nasa.gov/dataset/li-ion-battery-aging-datasets)
and [PCoE data repository](https://www.nasa.gov/intelligent-systems-division/discovery-and-systems-health/pcoe/pcoe-data-set-repository/).
Processed tables are included in this repository. Raw MATLAB files, Python
environments, runtime logs and local credentials are excluded from Git.
