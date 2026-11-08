"""Dataset loading and feature extraction for CELLWISE.

Responsibilities
----------------
* Parse the NASA PCoE battery .mat files (structure verified, see README).
* Reduce every discharge cycle to five understandable summary features.
* Load an uploaded CSV / Excel / .mat file and normalise its column names.
* Provide a clearly-labelled synthetic demo when no dataset is available.

There is ONE function that turns a voltage/current/temperature window into
features (`summarise_window`). It is used for NASA discharge cycles and for
hardware pulse windows, so the definitions cannot drift apart.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.io import loadmat

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
RAW_NASA_DIR = DATA_DIR / "raw" / "nasa" / "mat"
PROCESSED_DIR = DATA_DIR / "processed"
CYCLES_CSV = PROCESSED_DIR / "nasa_cycles.csv"
TRACES_CSV = PROCESSED_DIR / "nasa_traces.csv"
MODELS_DIR = ROOT / "models"

for _d in (DATA_DIR, PROCESSED_DIR, MODELS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

RATED_CAPACITY_AH = 2.0  # documented rating of the NASA ARC 18650 cells

# --------------------------------------------------------------------------- #
# The feature set (small and explainable on purpose)
# --------------------------------------------------------------------------- #
FEATURE_INFO: dict[str, dict[str, str]] = {
    "mean_voltage_v": {
        "label": "Mean discharge voltage",
        "unit": "V",
        "description": "Average voltage across the full discharge; depends on "
                       "state of charge, load, temperature and cell condition.",
        "pulse_equivalent": "Mean voltage during the pulse window",
    },
    "min_voltage_v": {
        "label": "Minimum discharge voltage",
        "unit": "V",
        "description": "Lowest recorded voltage during discharge; affected by "
                       "the test's cutoff setting and sampling as well as the cell.",
        "pulse_equivalent": "End-of-pulse voltage",
    },
    "mean_current_a": {
        "label": "Mean discharge current",
        "unit": "A",
        "description": "Average current during the discharge. In NASA data it is "
                       "almost constant (~2 A), so it explains little here.",
        "pulse_equivalent": "Pulse current",
    },
    "max_temp_c": {
        "label": "Maximum temperature",
        "unit": "°C",
        "description": "Highest measured temperature during the discharge; "
                       "also depends on ambient conditions, load and cooling.",
        "pulse_equivalent": "Temperature at the end of the pulse",
    },
    "duration_s": {
        "label": "Discharge duration",
        "unit": "s",
        "description": "How long the discharge lasted. WARNING: at constant "
                       "current, duration x current IS the capacity, so this "
                       "feature makes the prediction circular.",
        "pulse_equivalent": "Not available - a rapid pulse has a fixed duration",
    },
}

# Used by default. Duration is excluded because it directly determines the
# target for a constant-current discharge (see FEATURE_INFO).
DEFAULT_FEATURES = ["mean_voltage_v", "min_voltage_v", "mean_current_a", "max_temp_c"]
OPTIONAL_FEATURES = ["duration_s"]

CYCLE_COLUMNS = [
    "cell_id", "cycle_index", "capacity_ah", "rated_capacity_ah",
    "mean_voltage_v", "min_voltage_v", "mean_current_a", "max_temp_c", "duration_s",
]

# Accepted header names when a CSV is uploaded. Only these are used; anything
# else is reported to the user instead of being guessed at.
ALIASES = {
    "cell_id": ["cell_id", "battery_id", "battery", "cell", "cellid", "barcode", "id"],
    "cycle_index": ["cycle_index", "cycle", "cycle_no", "cycle_number", "cycleid"],
    "time_s": ["time_s", "time", "elapsed_s", "timestamp", "t_s", "t"],
    "voltage_v": ["voltage_v", "voltage", "v", "cell_voltage"],
    "current_a": ["current_a", "current", "i", "amps"],
    "temperature_c": ["temperature_c", "temperature", "temp_c", "temp"],
    "capacity_ah": ["capacity_ah", "capacity", "discharge_capacity_ah", "ah"],
    "rated_capacity_ah": ["rated_capacity_ah", "rated_capacity", "nominal_capacity_ah"],
    "mean_voltage_v": ["mean_voltage_v", "mean_voltage", "avg_voltage_v"],
    "min_voltage_v": ["min_voltage_v", "min_voltage"],
    "mean_current_a": ["mean_current_a", "mean_current"],
    "max_temp_c": ["max_temp_c", "max_temperature_c", "max_temp"],
    "duration_s": ["duration_s", "duration", "discharge_duration_s"],
}


@dataclass
class Dataset:
    """A cycle-level table plus optional raw traces."""

    cycles: pd.DataFrame
    traces: pd.DataFrame | None
    source: str
    is_synthetic: bool = False
    notes: list[str] | None = None

    @property
    def cells(self) -> list[str]:
        return sorted(self.cycles["cell_id"].dropna().astype(str).unique())

    @property
    def n_cells(self) -> int:
        return len(self.cells)

    def rated(self, cell_id: str) -> float:
        rows = self.cycles[self.cycles["cell_id"] == cell_id]
        if "rated_capacity_ah" in rows and rows["rated_capacity_ah"].notna().any():
            return float(rows["rated_capacity_ah"].dropna().iloc[0])
        return RATED_CAPACITY_AH


# --------------------------------------------------------------------------- #
# The one feature function
# --------------------------------------------------------------------------- #
def summarise_window(
    time_s,
    voltage_v,
    current_a,
    temperature_c,
    *,
    min_current_a: float = 0.3,
) -> dict:
    """Reduce a measured window to the five explainable summary features.

    Samples below `min_current_a` are ignored so that rest periods before or
    after the load do not dilute the average voltage or current.
    """
    t = np.asarray(time_s, dtype=float).ravel()
    v = np.asarray(voltage_v, dtype=float).ravel()
    i = np.asarray(current_a, dtype=float).ravel()
    temp = np.asarray(temperature_c, dtype=float).ravel()
    n = min(t.size, v.size, i.size, temp.size)
    t, v, i, temp = t[:n], v[:n], i[:n], temp[:n]

    load = np.isfinite(i) & (np.abs(i) >= min_current_a) & np.isfinite(v)
    if load.sum() < 3:
        load = np.isfinite(v) & np.isfinite(i)
    if load.sum() == 0:
        raise ValueError("window contains no usable samples")

    t_load = t[load]
    duration = float(np.nanmax(t_load) - np.nanmin(t_load)) if t_load.size else math.nan
    temp_load = temp[load]
    if not np.isfinite(temp_load).any():
        temp_load = temp
    return {
        "mean_voltage_v": float(np.nanmean(v[load])),
        "min_voltage_v": float(np.nanmin(v[load])),
        "mean_current_a": float(np.nanmean(np.abs(i[load]))),
        "max_temp_c": float(np.nanmax(temp_load)),
        "duration_s": duration,
    }


# --------------------------------------------------------------------------- #
# NASA .mat parsing
# --------------------------------------------------------------------------- #
def _array(obj, name: str) -> np.ndarray | None:
    value = getattr(obj, name, None)
    if value is None:
        return None
    try:
        arr = np.asarray(value)
    except Exception:  # noqa: BLE001
        return None
    if arr.dtype.kind == "c":
        arr = np.abs(arr)
    try:
        return arr.astype(float).ravel()
    except (TypeError, ValueError):
        return None


def _scalar(obj, name: str) -> float:
    value = getattr(obj, name, None)
    if value is None:
        return math.nan
    try:
        arr = np.asarray(value, dtype=float).ravel()
    except (TypeError, ValueError):
        return math.nan
    return float(arr[0]) if arr.size else math.nan


def cycles_from_mat(path: str | Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parse one NASA .mat file into a cycle table + raw discharge traces.

    Verified structure of B0005/B0006/B0007/B0018:
        root.cycle[i].type        'charge' | 'discharge' | 'impedance'
        root.cycle[i].time        [Y M D h m s] date vector (NOT sample times)
        root.cycle[i].data.Time   elapsed seconds per sample
        data.Voltage_measured, data.Current_measured, data.Temperature_measured
        data.Capacity             measured discharge capacity in Ah
    Current is positive on charge and negative on discharge.
    """
    path = Path(path)
    mat = loadmat(str(path), squeeze_me=True, struct_as_record=False)
    keys = [k for k in mat if not k.startswith("__")]
    if not keys:
        raise ValueError(f"{path.name}: no battery struct found")
    cell_id = path.stem
    root = mat[cell_id] if cell_id in mat else mat[keys[0]]

    cycle_structs = getattr(root, "cycle", None)
    if cycle_structs is None:
        raise ValueError(f"{path.name}: no 'cycle' field")
    if isinstance(cycle_structs, np.ndarray):
        cycle_structs = list(cycle_structs.ravel())
    else:
        cycle_structs = [cycle_structs]

    cycle_rows, trace_rows = [], []
    discharge_index = 0

    for step in cycle_structs:
        if str(getattr(step, "type", "")).strip().lower() != "discharge":
            continue
        data = getattr(step, "data", None)
        if data is None:
            continue
        time_s = _array(data, "Time")
        voltage = _array(data, "Voltage_measured")
        current = _array(data, "Current_measured")
        temperature = _array(data, "Temperature_measured")
        if time_s is None or voltage is None or current is None:
            continue
        n = min(time_s.size, voltage.size, current.size)
        if n < 5:
            continue
        time_s, voltage, current = time_s[:n], voltage[:n], current[:n]
        temperature = temperature[:n] if (temperature is not None and temperature.size >= n) else np.full(n, np.nan)

        discharge_index += 1
        current = -current  # NASA convention: negative while discharging

        capacity = _scalar(data, "Capacity")
        if not math.isfinite(capacity):
            capacity = float(np.trapezoid(np.abs(current), time_s)) / 3600.0

        try:
            features = summarise_window(time_s, voltage, current, temperature)
        except ValueError:
            continue

        cycle_rows.append(
            {
                "cell_id": cell_id,
                "cycle_index": discharge_index,
                "capacity_ah": capacity,
                "rated_capacity_ah": RATED_CAPACITY_AH,
                **features,
            }
        )
        for k in range(n):
            trace_rows.append(
                {
                    "cell_id": cell_id,
                    "cycle_index": discharge_index,
                    "time_s": float(time_s[k] - time_s[0]),
                    "voltage_v": float(voltage[k]),
                    "current_a": float(current[k]),
                    "temperature_c": float(temperature[k]),
                }
            )

    cycles = pd.DataFrame(cycle_rows)
    traces = pd.DataFrame(trace_rows)
    if len(cycles):
        cycles = cycles[CYCLE_COLUMNS].sort_values(["cell_id", "cycle_index"]).reset_index(drop=True)
    return cycles, traces


def load_nasa_folder(folder: str | Path = RAW_NASA_DIR) -> Dataset:
    folder = Path(folder)
    files = sorted(p for p in folder.glob("*.mat") if p.stem.startswith("B"))
    if not files:
        raise FileNotFoundError(f"no NASA .mat files in {folder}")

    cycles, traces = [], []
    for path in files:
        c, t = cycles_from_mat(path)
        cycles.append(c)
        traces.append(t)
    return Dataset(
        cycles=pd.concat(cycles, ignore_index=True),
        traces=pd.concat(traces, ignore_index=True),
        source="NASA PCoE Battery Aging (ARC) - measured discharge cycles",
        notes=[f"Parsed {len(files)} cells from {folder.name}."],
    )


# --------------------------------------------------------------------------- #
# Persistence / startup
# --------------------------------------------------------------------------- #
def thin_traces(traces: pd.DataFrame | None, max_points_per_cycle: int = 120) -> pd.DataFrame | None:
    """Keep plots accurate but the CSV small: evenly sample long traces."""
    if traces is None or len(traces) == 0:
        return traces
    parts = []
    for _, group in traces.groupby(["cell_id", "cycle_index"], sort=False):
        if len(group) > max_points_per_cycle:
            step = int(np.ceil(len(group) / max_points_per_cycle))
            group = group.iloc[::step]
        parts.append(group)
    return pd.concat(parts, ignore_index=True)


def save_dataset(dataset: Dataset) -> None:
    dataset.cycles.to_csv(CYCLES_CSV, index=False)
    traces = thin_traces(dataset.traces)
    if traces is not None and len(traces):
        traces.to_csv(TRACES_CSV, index=False)


def load_processed() -> Dataset | None:
    if not CYCLES_CSV.exists():
        return None
    cycles = pd.read_csv(CYCLES_CSV)
    traces = pd.read_csv(TRACES_CSV) if TRACES_CSV.exists() else None
    if "cell_id" not in cycles or "capacity_ah" not in cycles:
        return None
    return Dataset(
        cycles=cycles,
        traces=traces,
        source="NASA PCoE Battery Aging (ARC) - measured discharge cycles",
        notes=["Loaded from data/processed/nasa_cycles.csv."],
    )


def ensure_dataset() -> Dataset | None:
    """Load processed data, or build it from the raw .mat files if present."""
    dataset = load_processed()
    if dataset is not None:
        return dataset
    if RAW_NASA_DIR.exists() and any(RAW_NASA_DIR.glob("B*.mat")):
        dataset = load_nasa_folder(RAW_NASA_DIR)
        save_dataset(dataset)
        return dataset
    return None


# --------------------------------------------------------------------------- #
# Uploaded files
# --------------------------------------------------------------------------- #
def _read_table(source, name: str) -> pd.DataFrame:
    suffix = Path(name).suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(source)
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            if hasattr(source, "seek"):
                source.seek(0)
            return pd.read_csv(source, sep=None, engine="python", encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("could not read the file as CSV")


def _normalise(name) -> str:
    """'Mean Voltage (V)' -> 'mean_voltage_v'."""
    text = str(name).strip().lower()
    text = text.replace("%", "pct")
    text = __import__("re").sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def guess_columns(df: pd.DataFrame) -> dict[str, str | None]:
    normalised = {_normalise(c): c for c in df.columns}
    found: dict[str, str | None] = {}
    used: set[str] = set()
    for canonical, aliases in ALIASES.items():
        match = None
        for alias in aliases:
            if alias in normalised and normalised[alias] not in used:
                match = normalised[alias]
                break
        if match:
            used.add(match)
        found[canonical] = match
    return found


def load_uploaded(file) -> Dataset:
    """Accept a NASA .mat, a cycle-summary CSV, or a raw trace CSV."""
    name = getattr(file, "name", "uploaded")
    suffix = Path(name).suffix.lower()

    if suffix == ".mat":
        tmp = DATA_DIR / "uploads"
        tmp.mkdir(parents=True, exist_ok=True)
        target = tmp / Path(name).name
        target.write_bytes(file.getvalue())
        cycles, traces = cycles_from_mat(target)
        if cycles.empty:
            raise ValueError("no discharge cycles found in this .mat file")
        return Dataset(
            cycles=cycles, traces=traces,
            source=f"Uploaded MATLAB file: {name}",
            notes=["Parsed with the NASA .mat reader."],
        )

    raw = _read_table(file, name)
    if raw.empty:
        raise ValueError("the file has no rows")

    mapping = guess_columns(raw)
    renames = {src: dst for dst, src in mapping.items() if src}
    df = raw.rename(columns=renames)

    has_features = all(f in df.columns for f in DEFAULT_FEATURES)
    has_traces = all(c in df.columns for c in ("time_s", "voltage_v", "current_a", "temperature_c"))

    if has_features and "capacity_ah" in df.columns:
        if "cell_id" not in df.columns:
            df["cell_id"] = "CELL-1"
        if "cycle_index" not in df.columns:
            df["cycle_index"] = np.arange(1, len(df) + 1)
        if "rated_capacity_ah" not in df.columns:
            df["rated_capacity_ah"] = np.nan
        for col in CYCLE_COLUMNS:
            if col not in df.columns:
                df[col] = np.nan
        return Dataset(
            cycles=df[CYCLE_COLUMNS].copy(),
            traces=None,
            source=f"Uploaded summary table: {name}",
            notes=["Features were taken directly from the file (no extraction)."],
        )

    if has_traces:
        if "cell_id" not in df.columns:
            df["cell_id"] = "CELL-1"
        if "cycle_index" not in df.columns:
            df["cycle_index"] = 1
        rows, parts = [], []
        for (cell, cycle), group in df.groupby(["cell_id", "cycle_index"], sort=False):
            group = group.sort_values("time_s")
            try:
                features = summarise_window(
                    group["time_s"], group["voltage_v"], group["current_a"], group["temperature_c"]
                )
            except ValueError:
                continue
            capacity = np.nan
            if "capacity_ah" in group.columns and group["capacity_ah"].notna().any():
                capacity = float(group["capacity_ah"].dropna().iloc[0])
            rows.append(
                {
                    "cell_id": str(cell),
                    "cycle_index": int(cycle),
                    "capacity_ah": capacity,
                    "rated_capacity_ah": (
                        float(group["rated_capacity_ah"].dropna().iloc[0])
                        if "rated_capacity_ah" in group.columns and group["rated_capacity_ah"].notna().any()
                        else np.nan
                    ),
                    **features,
                }
            )
            parts.append(
                group.assign(cell_id=str(cell), cycle_index=int(cycle))[
                    ["cell_id", "cycle_index", "time_s", "voltage_v", "current_a", "temperature_c"]
                ]
            )
        if not rows:
            raise ValueError("no usable discharge windows were found")
        frame = pd.DataFrame(rows)
        if frame["capacity_ah"].isna().all():
            raise ValueError(
                "this file has no measured capacity column, so the model cannot learn from it. "
                "Add a 'capacity_ah' column (the measured discharge capacity per cycle)."
            )
        return Dataset(
            cycles=frame,
            traces=pd.concat(parts, ignore_index=True),
            source=f"Uploaded trace data: {name}",
            notes=["Features were extracted with summarise_window()."],
        )

    required = ", ".join(DEFAULT_FEATURES + ["capacity_ah"])
    raise ValueError(
        f"Could not find the required columns. Need either the feature columns "
        f"({required}) or raw trace columns (time_s, voltage_v, current_a, temperature_c). "
        f"Columns found: {', '.join(map(str, raw.columns))}"
    )


# --------------------------------------------------------------------------- #
# Demo data (only used when nothing else is available)
# --------------------------------------------------------------------------- #
DEMO_NOTICE = (
    "Demo data: generated by a simple ageing model in software. "
    "Not measurements from real cells."
)


def demo_dataset(n_cells: int = 4, cycles_per_cell: int = 120, seed: int = 7) -> Dataset:
    rng = np.random.default_rng(seed)
    rows = []
    for c in range(n_cells):
        cell = f"DEMO-{c + 1:02d}"
        rated = float(rng.choice([2.0, 2.5, 3.0]))
        start = 0.92 + 0.06 * rng.random()
        fade = 0.30 + 0.12 * rng.random()
        for k in range(1, cycles_per_cell + 1):
            age = (k - 1) / (cycles_per_cell - 1)
            soh = max(0.45, start - fade * age ** 0.85)
            capacity = rated * soh
            v_mean = 3.60 - 0.18 * (1 - soh) + rng.normal(0, 0.004)
            v_min = 2.70 - 0.35 * (1 - soh) + rng.normal(0, 0.01)
            temp = 33.0 + 8.0 * (1 - soh) + rng.normal(0, 0.2)
            rows.append(
                {
                    "cell_id": cell,
                    "cycle_index": k,
                    "capacity_ah": capacity + rng.normal(0, 0.004),
                    "rated_capacity_ah": rated,
                    "mean_voltage_v": v_mean,
                    "min_voltage_v": v_min,
                    "mean_current_a": 2.0 + rng.normal(0, 0.002),
                    "max_temp_c": temp,
                    "duration_s": capacity * 3600 / 2.0,
                }
            )
    return Dataset(
        cycles=pd.DataFrame(rows),
        traces=None,
        source="Synthetic demo (illustrative data)",
        is_synthetic=True,
        notes=[DEMO_NOTICE],
    )
