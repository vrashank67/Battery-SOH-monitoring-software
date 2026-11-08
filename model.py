"""Capacity model: Linear Regression vs Random Forest, nothing else.

Design rules
------------
* Two models only.
* Validation is grouped by battery ID, so a battery never appears in both the
  training and the test set. With only a few batteries this is leave-one-battery-out.
* Capacity (or SOH) is never an input feature.
* All metrics shown in the dashboard come from out-of-fold predictions produced
  here. Nothing is hard-coded.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, KFold, LeaveOneGroupOut
from sklearn.pipeline import Pipeline

MODEL_PATH = Path(__file__).resolve().parent / "models" / "capacity_model.joblib"

LINEAR = "Linear Regression"
FOREST = "Random Forest"

FORBIDDEN_FEATURES = {
    "capacity_ah", "soh", "soh_pct", "cell_id", "cycle_index",
    "rated_capacity_ah", "predicted_capacity_ah",
}


@dataclass
class ModelBundle:
    features: list[str]
    target: str
    metrics: pd.DataFrame                 # Model | MAE | RMSE | R2
    oof: pd.DataFrame                     # cell_id, cycle_index, measured, linear, forest
    best_name: str
    estimator: Pipeline                   # the chosen model, fitted on every row
    fitted: dict[str, Pipeline]           # both models fitted on every row
    importance: pd.DataFrame              # Random Forest feature importance
    coefficients: pd.DataFrame            # Linear Regression coefficients
    n_rows: int
    n_cells: int
    split_label: str
    warnings: list[str] = field(default_factory=list)
    fingerprint: str = ""
    ranges: dict = field(default_factory=dict)   # feature -> (min, max) seen in training
    source: str = ""                              # where the training data came from
    is_synthetic: bool = False

    # -- convenience ------------------------------------------------------- #
    @property
    def best_metrics(self) -> dict:
        row = self.metrics[self.metrics["Model"] == self.best_name]
        return row.iloc[0].to_dict() if len(row) else {}

    def predict(self, features: dict) -> float:
        row = pd.DataFrame([{f: features.get(f, np.nan) for f in self.features}])
        value = float(self.estimator.predict(row[self.features])[0])
        return max(0.0, value)

    def predict_frame(self, df: pd.DataFrame) -> pd.Series:
        values = self.estimator.predict(df.reindex(columns=self.features).astype(float))
        return pd.Series(np.clip(values, 0, None), index=df.index)

    def top_features(self, k: int = 3) -> list[str]:
        if len(self.importance):
            return self.importance.head(k)["feature"].tolist()
        if len(self.coefficients):
            return self.coefficients.reindex(
                self.coefficients["weight"].abs().sort_values(ascending=False).index
            ).head(k)["feature"].tolist()
        return self.features[:k]

    def out_of_range(self, features: dict) -> list[str]:
        """Features whose value falls outside the range seen during training."""
        outside = []
        for name, (low, high) in (self.ranges or {}).items():
            value = features.get(name)
            if value is None or not math.isfinite(float(value)):
                continue
            if float(value) < low or float(value) > high:
                outside.append(name)
        return outside


# --------------------------------------------------------------------------- #
# Training
# --------------------------------------------------------------------------- #
def _splitter(n_cells: int):
    if n_cells >= 7:
        return GroupKFold(n_splits=5), "5-fold GroupKFold by battery"
    if n_cells >= 2:
        return LeaveOneGroupOut(), f"leave-one-battery-out ({n_cells} folds)"
    return KFold(n_splits=5, shuffle=True, random_state=42), "5-fold random split (small dataset)"


def train(
    cycles: pd.DataFrame,
    features: list[str],
    target: str = "capacity_ah",
    random_state: int = 42,
) -> ModelBundle:
    if target not in cycles.columns:
        raise ValueError(f"target column {target!r} is missing")
    leaked = FORBIDDEN_FEATURES.intersection(features)
    if leaked:
        raise ValueError(f"refusing to use {sorted(leaked)} as features (target or identity)")
    if not features:
        raise ValueError("select at least one feature")

    df = cycles.copy()
    df[target] = pd.to_numeric(df[target], errors="coerce")
    df = df.dropna(subset=[target])
    for col in features:
        df[col] = pd.to_numeric(df.get(col), errors="coerce")
    df = df.dropna(subset=features, how="all")
    if len(df) < 20:
        raise ValueError(f"only {len(df)} usable cycles; need at least 20")

    groups = df["cell_id"].astype(str) if "cell_id" in df.columns else pd.Series("CELL-1", index=df.index)
    n_cells = int(groups.nunique())
    splitter, split_label = _splitter(n_cells)

    warnings: list[str] = []
    if n_cells < 2:
        warnings.append(
            "Only one battery is available, so a battery-level split is impossible. "
            "The metrics come from a random cycle split and are optimistic."
        )
    if 2 <= n_cells < 5:
        warnings.append(
            f"Only {n_cells} batteries: leave-one-out is the best available split, "
            "but the estimate of real-world accuracy is weak."
        )
    if df[target].nunique() < 10:
        warnings.append("Very few distinct capacity values; metrics may be unstable.")

    X = df[features].astype(float)
    y = df[target].astype(float)

    folds = list(splitter.split(X, y, groups))
    predictions = {
        LINEAR: np.full(len(df), np.nan),
        FOREST: np.full(len(df), np.nan),
    }

    for train_idx, test_idx in folds:
        for name, model in _blank_models(random_state).items():
            model.fit(X.iloc[train_idx], y.iloc[train_idx])
            predictions[name][test_idx] = model.predict(X.iloc[test_idx])

    metric_rows = []
    for name, pred in predictions.items():
        metric_rows.append(
            {
                "Model": name,
                "MAE (Ah)": mean_absolute_error(y, pred),
                "RMSE (Ah)": math.sqrt(mean_squared_error(y, pred)),
                "R²": r2_score(y, pred),
            }
        )
    metrics = pd.DataFrame(metric_rows).sort_values("MAE (Ah)").reset_index(drop=True)
    best_name = str(metrics.iloc[0]["Model"])

    oof = pd.DataFrame(
        {
            "cell_id": groups.to_numpy(),
            "cycle_index": df["cycle_index"].to_numpy() if "cycle_index" in df.columns else np.arange(len(df)),
            "measured": y.to_numpy(),
            "linear": predictions[LINEAR],
            "forest": predictions[FOREST],
        }
    )

    # Refit both models on every row for deployment.
    fitted = {}
    for name, model in _blank_models(random_state).items():
        model.fit(X, y)
        fitted[name] = model

    importance = pd.DataFrame(columns=["feature", "importance"])
    forest_model = fitted[FOREST].named_steps["model"]
    importance = (
        pd.DataFrame({"feature": features, "importance": forest_model.feature_importances_})
        .sort_values("importance", ascending=False, ignore_index=True)
    )

    linear_model = fitted[LINEAR].named_steps["model"]
    coefficients = pd.DataFrame(
        {"feature": features, "coefficient": linear_model.coef_, "intercept": linear_model.intercept_}
    )
    coefficients["weight"] = coefficients["coefficient"].abs()

    ranges = {f: (float(df[f].min()), float(df[f].max())) for f in features}

    fingerprint = hashlib.sha256(
        (",".join(features) + "|" + "|".join(map(str, np.round(y.to_numpy()[:200], 5)))).encode()
    ).hexdigest()[:12]

    return ModelBundle(
        features=list(features),
        target=target,
        metrics=metrics,
        oof=oof,
        best_name=best_name,
        estimator=fitted[best_name],
        fitted=fitted,
        importance=importance,
        coefficients=coefficients,
        n_rows=int(len(df)),
        n_cells=n_cells,
        split_label=split_label,
        warnings=warnings,
        fingerprint=fingerprint,
        ranges=ranges,
    )


def _blank_models(random_state: int) -> dict[str, Pipeline]:
    return {
        LINEAR: Pipeline(
            [
                ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("model", LinearRegression()),
            ]
        ),
        FOREST: Pipeline(
            [
                ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                (
                    "model",
                    RandomForestRegressor(
                        n_estimators=200,
                        min_samples_leaf=4,
                        max_depth=12,
                        random_state=random_state,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
    }


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def save(bundle: ModelBundle, path: Path = MODEL_PATH) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": 3,
        "features": bundle.features,
        "target": bundle.target,
        "metrics": bundle.metrics,
        "oof": bundle.oof,
        "best_name": bundle.best_name,
        "estimator": bundle.estimator,
        "fitted": bundle.fitted,
        "importance": bundle.importance,
        "coefficients": bundle.coefficients,
        "n_rows": bundle.n_rows,
        "n_cells": bundle.n_cells,
        "split_label": bundle.split_label,
        "warnings": bundle.warnings,
        "fingerprint": bundle.fingerprint,
        "ranges": bundle.ranges,
        "source": bundle.source,
        "is_synthetic": bundle.is_synthetic,
    }
    tmp = path.with_suffix(".tmp")
    joblib.dump(payload, tmp)
    tmp.replace(path)
    return path


def load(path: Path = MODEL_PATH) -> ModelBundle | None:
    path = Path(path)
    if not path.exists():
        return None
    try:
        payload = joblib.load(path)
    except Exception:  # noqa: BLE001 - a stale/corrupt artifact must not break the app
        return None
    if payload.get("schema") != 3:
        return None
    return ModelBundle(**{k: v for k, v in payload.items() if k != "schema"})


# --------------------------------------------------------------------------- #
# Small helpers used by the explanation panel
# --------------------------------------------------------------------------- #
