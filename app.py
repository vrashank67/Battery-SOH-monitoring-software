"""CELLWISE | Phase 2 software prototype.

Compare discharge-based capacity models and prepare for a future calibrated
pulse-to-SOH device. Phase 2 software prototype.

Run:  streamlit run app.py
"""

from __future__ import annotations

import math
import hashlib
import time
from html import escape
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data_loader as dl
import hardware as hw
import model as ml
import sensor_monitor as sm

# --------------------------------------------------------------------------- #
# Page setup
# --------------------------------------------------------------------------- #
st.set_page_config(
    page_title="CELLWISE | Phase 2",
    page_icon="▤",
    layout="wide",
    initial_sidebar_state="collapsed",
)

NAVY = "#F5F6F8"
PANEL = "#FFFFFF"
TEXT = "#202D3D"
MUTED = "#526174"
DIM = "#667487"
CYAN = "#355D7D"
BLUE = "#567B99"
GREEN = "#4F7466"
AMBER = "#916D34"
RED = "#A25555"
BORDER = "#DCE2E8"
FEATURE_SHORT_LABELS = {
    "mean_voltage_v": "Mean voltage", "min_voltage_v": "Minimum voltage",
    "mean_current_a": "Mean current", "max_temp_c": "Max. temperature", "duration_s": "Duration",
}

CSS = f"""
<style>
html, body, .stApp, button, input, textarea {{ font-family: 'Segoe UI', sans-serif; }}
.stApp {{ background: {NAVY}; color: {TEXT}; }}
[data-testid="stHeader"] {{ display: none; }}
.block-container {{ padding-top: 2.5rem; padding-bottom: 2rem; max-width: 1220px; }}
h1, h2, h3, h4 {{ color: {TEXT}; letter-spacing: -0.025em; }}
h1 {{ font-size: 2.15rem !important; font-weight: 650 !important; padding-top: .3rem; }}
h2 {{ font-size: 1.3rem !important; }}
h3 {{ font-size: 1.05rem !important; }}
hr {{ border-color: {BORDER}; }}
.cw-eyebrow {{ font-size: .85rem; color: {MUTED}; letter-spacing: .12em; font-weight: 650; }}
.cw-intro {{ color: {MUTED}; max-width: 800px; font-size: .95rem; line-height: 1.65; margin: 0 0 20px; }}
.cw-card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px;
    padding: 18px; min-height: 150px; box-sizing: border-box; box-shadow: none; }}
.cw-label {{ font-size: .9rem; color: {MUTED}; font-weight: 600; }}
.cw-value {{ font-size: 1.8rem; font-weight: 650; color: {TEXT}; margin-top: 7px; line-height: 1.2; }}
.cw-unit {{ font-size: .85rem; font-weight: 400; color: {MUTED}; margin-left: 5px; }}
.cw-note {{ font-size: .875rem; color: {MUTED}; margin-top: 8px; line-height: 1.5; }}
.cw-pill {{ display: inline-flex; align-items: center; gap: 6px; font-size: .72rem;
    font-weight: 600; padding: 4px 9px; border-radius: 4px; border: 1px solid {BORDER};
    background: #EEF1F4; color: {MUTED}; white-space: nowrap; }}
.cw-dot {{ display: none; }}
.t-green {{ background: #EDF3EF; color: #416454; }}
.t-amber {{ background: #F5F0E6; color: #7B602E; }}
.t-red {{ background: #F6EEEE; color: #8D4646; }}
.cw-sec {{ display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
    gap: 6px; margin: 26px 0 12px; }}
.cw-sec h3 {{ font-size: 1.04rem; margin: 0; font-weight: 650; color: {TEXT}; }}
.cw-sec span {{ font-size: .875rem; color: {MUTED}; }}
.cw-note-box {{ border: 1px solid {BORDER}; background: #EDF1F5;
    border-left: 3px solid {CYAN}; border-radius: 4px; padding: 12px 15px;
    font-size: .95rem; color: {MUTED}; line-height: 1.6; margin: 10px 0; }}
.cw-note-box b {{ color: {TEXT}; }}
.n-warn {{ background: #F7F3EB; border-left-color: {AMBER}; }}
.n-good {{ background: #EEF4F0; border-left-color: {GREEN}; }}
.n-bad {{ background: #F7EEEE; border-left-color: {RED}; }}
[data-testid="stWidgetLabel"] p {{ font-size: .9rem !important; color: {MUTED}; font-weight: 500; }}
.stButton > button, .stDownloadButton > button {{ border-radius: 4px; font-size: .85rem; font-weight: 500; }}
[data-testid="stDataFrame"] {{ border: 1px solid {BORDER}; border-radius: 5px; overflow: hidden; }}
[data-testid="stExpander"] {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 5px; }}
[data-testid="stPlotlyChart"] {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 5px; padding: 0; overflow: hidden; }}
[data-testid="stMetric"] {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 5px; padding: 12px; }}
[data-testid="stSegmentedControl"] {{ margin: 10px 0 18px; }}
.cw-step {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 5px;
    padding: 16px; min-height: 190px; box-sizing: border-box; }}
.cw-step small {{ color: {CYAN}; font-size: .8rem; font-weight: 650; }}
.cw-step strong {{ display: block; margin: 7px 0; font-size: .94rem; color: {TEXT}; }}
.cw-step p {{ margin: 0; font-size: .9rem; color: {MUTED}; line-height: 1.6; }}
@media (max-width: 700px) {{
    .block-container {{ padding-top: 1.5rem; }}
    h1 {{ font-size: 1.7rem !important; }}
    .cw-card, .cw-step {{ min-height: auto; height: auto; }}
    .cw-sec {{ display: block; }}
}}
</style>
"""
st.html(CSS)

PLOT_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}

try:
    import plotly.io as pio

    _tpl = go.layout.Template()
    _tpl.layout = go.Layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, sans-serif", size=12, color= MUTED),
        colorway=[CYAN, BLUE, GREEN, AMBER, "#7D718A", RED],
        xaxis=dict(gridcolor="#E7EBF0", zerolinecolor="#DCE2E8",
                   linecolor="#DCE2E8", automargin=True),
        yaxis=dict(gridcolor="#E7EBF0", zerolinecolor="#DCE2E8",
                   linecolor="#DCE2E8", automargin=True),
        hoverlabel=dict(bgcolor=PANEL, bordercolor=CYAN,
                        font=dict(color=TEXT, family="Inter, Segoe UI, sans-serif")),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, bgcolor="rgba(0,0,0,0)",
                    font=dict(size=11)),
        margin=dict(l=10, r=10, t=28, b=10),
    )
    pio.templates["cellwise"] = _tpl
    pio.templates.default = "cellwise"
except Exception:  # noqa: BLE001 - theming must never block the app
    pass


# --------------------------------------------------------------------------- #
# Tiny UI components
# --------------------------------------------------------------------------- #
def card(label: str, value, unit: str = "", note: str = "", accent: str = CYAN) -> None:
    st.html(
        f'<div class="cw-card" style="--accent:{accent}">'
        f'<div class="cw-label">{label}</div>'
        f'<div class="cw-value">{value}<span class="cw-unit">{unit}</span></div>'
        f'<div class="cw-note">{note}</div></div>'
    )


def pill(text: str, tone: str = "gray") -> str:
    return f'<span class="cw-pill t-{tone}"><span class="cw-dot"></span>{text}</span>'


def note(text: str, tone: str = "info") -> None:
    st.html(f'<div class="cw-note-box n-{tone}">{text}</div>')


def section(title: str, sub: str = "") -> None:
    st.html(f'<div class="cw-sec"><h3>{title}</h3><span>{sub}</span></div>')


def fmt(value, digits: int = 2, unit: str = "", dash: str = "–") -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return dash
    if not math.isfinite(number):
        return dash
    return f"{number:,.{digits}f}{unit}"


def chart(fig: go.Figure, height: int = 420) -> None:
    fig.update_layout(
        height=max(height, 360), paper_bgcolor=PANEL, plot_bgcolor=PANEL,
        font=dict(family="Segoe UI, sans-serif", size=15, color=TEXT),
        margin=dict(l=80, r=40, t=72, b=70),
        legend=dict(orientation="h", yanchor="bottom", y=1.04, x=0,
                    font=dict(size=14), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(font_size=14, bgcolor=PANEL),
    )
    fig.update_xaxes(tickfont=dict(size=14, color=TEXT), title_font=dict(size=15),
                     title_standoff=18, nticks=7, showgrid=False, zeroline=False,
                     showline=True, linecolor="#A9B3BF", automargin=True)
    fig.update_yaxes(tickfont=dict(size=14, color=TEXT), title_font=dict(size=15),
                     title_standoff=16, nticks=6, gridcolor="#E3E8EE", zeroline=False,
                     showline=False, automargin=True)
    st.plotly_chart(fig, config=PLOT_CONFIG, width="stretch", theme=None)


def empty_chart(message: str, height: int = 290) -> None:
    fig = go.Figure()
    fig.add_annotation(text=message, x=0.5, y=0.5, xref="paper", yref="paper",
                       showarrow=False, font=dict(size=12, color=DIM))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    chart(fig, height)


# --------------------------------------------------------------------------- #
# Data + model bootstrap
# --------------------------------------------------------------------------- #
def current_dataset() -> dl.Dataset | None:
    uploaded = st.session_state.get("uploaded_dataset")
    if uploaded is not None:
        return uploaded
    if "dataset_cache" not in st.session_state:
        st.session_state["dataset_cache"] = dl.ensure_dataset()
    return st.session_state["dataset_cache"]


def current_bundle(dataset: dl.Dataset, features: list[str]) -> ml.ModelBundle:
    content_hash = int(pd.util.hash_pandas_object(dataset.cycles, index=True).sum())
    key = f"{dataset.source}|{content_hash}|{','.join(features)}"
    bundle = st.session_state.get("bundle")
    if bundle is None or st.session_state.get("bundle_key") != key:
        try:
            with st.spinner("Training Linear Regression and Random Forest…"):
                bundle = ml.train(dataset.cycles, features)
        except Exception as exc:  # noqa: BLE001
            st.error(f"Could not train a model on this dataset: {exc}")
            st.stop()
        bundle.source = dataset.source
        bundle.is_synthetic = dataset.is_synthetic
        if not dataset.is_synthetic:
            try:
                ml.save(bundle)
            except Exception:  # noqa: BLE001 - saving is a convenience
                pass
        st.session_state["bundle"] = bundle
        st.session_state["bundle_key"] = key
    return bundle


# --------------------------------------------------------------------------- #
# Top bar
# --------------------------------------------------------------------------- #
st.html('<div class="cw-eyebrow">CELLWISE / PHASE 2 PROJECT</div>')
st.title("Battery state of health estimation")
st.html('<p class="cw-intro">A software prototype for a proposed short electrical pulse test. '
        'Explore battery ageing data, capacity predictions and model evaluation.</p>')
if st.session_state.get("workspace") not in (None, "Project overview", "Dataset validation", "Hardware interface"):
    st.session_state.pop("workspace", None)
mode = st.segmented_control(
    "Project sections", ["Project overview", "Dataset validation", "Hardware interface"],
    default="Hardware interface" if st.query_params.get("view") == "hardware" else "Project overview",
    key="workspace", label_visibility="collapsed",
) or "Project overview"


def build_explanation(bundle, row, fleet, cell: str, estimated: float, soh: float) -> str:
    """A short explanation built only from the model's own numbers."""
    forest = bundle.best_name == ml.FOREST
    if forest:
        ranked = list(zip(bundle.importance["feature"], bundle.importance["importance"]))
    else:
        ranked = list(zip(bundle.coefficients.sort_values("weight", ascending=False)["feature"],
                          bundle.coefficients.sort_values("weight", ascending=False)["coefficient"]))
    if not ranked:
        ranked = [(f, 0.0) for f in bundle.features]
    top = ranked[:2]
    first_feature, first_weight = top[0]
    first_label = dl.FEATURE_INFO[first_feature]["label"].lower()

    if forest:
        weight_text = f"{first_weight * 100:.0f}% of impurity importance"
    else:
        weight_text = f"{first_weight:+.2f} Ah per unit"

    used = [first_feature]
    if (not forest or first_weight < 0.6) and len(top) > 1:
        second_feature, second_weight = top[1]
        second_label = dl.FEATURE_INFO[second_feature]["label"].lower()
        second_text = (
            f"{second_weight * 100:.0f}%" if forest else f"{second_weight:+.2f} Ah per unit"
        )
        driver = (f"mainly on <b>{first_label}</b> ({weight_text}) and "
                  f"<b>{second_label}</b> ({second_text})")
        used.append(second_feature)
    else:
        driver = f"<b>{first_label}</b> as its largest global weight ({weight_text})"

    def offset(feature: str) -> tuple[float, float]:
        """(value - fleet average, tolerance based on the training spread)."""
        value = float(row[feature])
        mean = float(fleet[feature])
        low, high = bundle.ranges.get(feature, (mean, mean))
        return value - mean, max(0.04 * (high - low), 1e-6)

    observations = []
    for feature in used:
        info = dl.FEATURE_INFO[feature]
        value = float(row[feature])
        mean = float(fleet[feature])
        delta, tolerance = offset(feature)
        if abs(delta) <= tolerance:
            observations.append(
                f"{info['label'].lower()} of <b>{value:.2f} {info['unit']}</b>, "
                "close to the fleet average"
            )
        else:
            where = "above" if delta > 0 else "below"
            observations.append(
                f"{info['label'].lower()} of <b>{value:.2f} {info['unit']}</b>, "
                f"{where} the fleet average of {mean:.2f} {info['unit']}"
            )
    seen = " and ".join(observations)

    return (
        f"The {bundle.best_name} estimate of <b>{estimated:.3f} Ah</b> ({soh:.1f}% SOH) uses "
        f"{driver}. For {cell} the inputs include {seen}. "
        "These are dataset-wide model weights, not an explanation of this individual prediction "
        "or evidence of a physical cause."
    )


# =========================================================================== #
# DATASET MODE
# =========================================================================== #
def render_dataset_mode() -> None:
    dataset = current_dataset()
    if dataset is None:
        dataset = dl.demo_dataset()
        st.session_state["dataset_cache"] = dataset

    if dataset.is_synthetic:
        note(
            "<b>Demo data.</b> No NASA dataset was found, so these numbers come from a "
            "software ageing model. Drop your dataset in the expander at the bottom, or run "
            "<code>python scripts/fetch_nasa.py</code>.",
            "warn",
        )
        st.write("")

    section("Dataset validation", "full discharge data · retrospective capacity estimation")
    note("<b>Scope of these results.</b> Features come from complete discharge cycles. "
         "The held-out errors below evaluate this dataset workflow; they do not validate a short pulse SOH test.")
    # The checkbox lives in the "About the model" expander; its state is read
    # here on the next rerun so the model can be retrained with it.
    features = list(dl.DEFAULT_FEATURES)
    if st.session_state.get("use_duration"):
        features.append("duration_s")
    bundle = current_bundle(dataset, features)
    cycles = dataset.cycles.copy()
    # Use out-of-fold predictions: the cell in each row was held out when that
    # prediction was made. Otherwise the dotted lines would be in-sample and
    # look more accurate than the model really is.
    pred_col = "forest" if bundle.best_name == ml.FOREST else "linear"
    oof = bundle.oof[["cell_id", "cycle_index", pred_col]].rename(columns={pred_col: "predicted_ah"})
    oof["cell_id"] = oof["cell_id"].astype(str)
    cycles["cell_id"] = cycles["cell_id"].astype(str)
    cycles = cycles.merge(oof, on=["cell_id", "cycle_index"], how="left")
    missing = cycles["predicted_ah"].isna()
    if missing.any():
        st.caption(f"Excluded {int(missing.sum())} records without usable held-out predictions.")
        cycles = cycles.loc[~missing].copy()
    cycles["rated_ah"] = [
        dataset.rated(c) for c in cycles["cell_id"].astype(str)
    ]
    cycles["soh_pct"] = 100.0 * cycles["predicted_ah"] / cycles["rated_ah"]

    latest = (
        cycles.sort_values("cycle_index").groupby("cell_id", as_index=False).tail(1)
    )
    measured_avg = float(latest["capacity_ah"].mean()) if latest["capacity_ah"].notna().any() else float("nan")
    measured_soh_avg = float((100.0 * latest["capacity_ah"] / latest["rated_ah"]).mean())
    soh_avg = float(latest["soh_pct"].mean())
    best = bundle.best_metrics

    # ---------------- B. four summary cards ---------------- #
    cols = st.columns(4, gap="medium")
    with cols[0]:
        card("Dataset batteries", f"{dataset.n_cells}", "",
             f"{len(cycles):,} discharge cycles", CYAN)
    with cols[1]:
        card("Average capacity", fmt(measured_avg, 2), "Ah",
             "measured, latest cycle per cell", BLUE)
    with cols[2]:
        card("Average estimated SOH", fmt(soh_avg, 1), "%",
             f"held-out predictions · measured {measured_soh_avg:.1f}%",
             GREEN if soh_avg >= 80 else AMBER)
    with cols[3]:
        card("Model MAE", fmt(best.get("MAE (Ah)"), 3), "Ah",
             f"{bundle.best_name} · {bundle.split_label}", "#7D718A")

    st.caption(
        f"MAE means average absolute prediction error: {best['MAE (Ah)'] * 1000:.0f} mAh "
        "on held-out cycles. It is an average across the dataset, not a guaranteed error for each battery."
    )
    if "duration_s" in bundle.features:
        st.warning("Discharge duration is enabled for the leakage demonstration. "
                   "Turn it off under ‘About the model and its limits’ to return to the baseline results.")

    st.write("")

    # A single battery and a full-width chart keep each comparison legible.
    section("Read the results", "choose a battery, then a graph")
    graph_cells = sorted(cycles["cell_id"].unique())
    graph_cell = st.selectbox("Battery shown in graphs", [*graph_cells, "All batteries"],
                              index=len(graph_cells) - 1, key="graph_cell")
    selected_cells = graph_cells if graph_cell == "All batteries" else [graph_cell]
    palette = ["#285A80", "#39735A", "#A36432", "#78608A", "#9B4545"]
    trend_tab, accuracy_tab = st.tabs(["Capacity over cycles", "Prediction accuracy"])

    with trend_tab:
        section("How capacity changes with use", graph_cell)
        fig = go.Figure()
        for k, cell in enumerate(selected_cells):
            part = cycles[cycles["cell_id"] == cell].sort_values("cycle_index")
            colour = palette[k % len(palette)]
            fig.add_trace(go.Scatter(
                x=part["cycle_index"], y=part["capacity_ah"], mode="lines",
                name=cell if len(selected_cells) > 1 else "Measured capacity",
                line=dict(color=colour, width=3),
                hovertemplate=f"{cell}<br>Cycle %{{x}}<br>Measured: %{{y:.3f}} Ah<extra></extra>",
            ))
            if len(selected_cells) == 1:
                fig.add_trace(go.Scatter(
                    x=part["cycle_index"], y=part["predicted_ah"], mode="lines",
                    name="Predicted capacity (held out)",
                    line=dict(color="#A36432", width=2.8, dash="dash"),
                    hovertemplate=f"{cell}<br>Cycle %{{x}}<br>Predicted: %{{y:.3f}} Ah<extra></extra>",
                ))
        fig.update_layout(xaxis_title="Discharge cycle number", yaxis_title="Capacity (Ah)", hovermode="x unified")
        fig.update_yaxes(tickformat=".2f")
        chart(fig, 430)
        if len(selected_cells) == 1:
            st.caption("Solid blue = measured capacity. Dashed brown = model prediction for a battery held out of training. "
                       "A larger gap means a larger prediction error; downward movement means lower remaining capacity.")
        else:
            st.caption("Each line is one battery’s measured capacity. Select a single battery to compare measured and predicted values.")

    with accuracy_tab:
        section("How close are the predictions?", f"{bundle.best_name} · {graph_cell}")
        fig = go.Figure()
        displayed = bundle.oof[bundle.oof["cell_id"].astype(str).isin(selected_cells)]
        for k, cell in enumerate(selected_cells):
            part = displayed[displayed["cell_id"].astype(str) == cell]
            fig.add_trace(go.Scatter(
                x=part["measured"], y=part[pred_col], mode="markers", name=cell,
                marker=dict(size=8, color=palette[k % len(palette)], opacity=0.7,
                            symbol=["circle", "square", "diamond", "triangle-up"][k % 4],
                            line=dict(color=PANEL, width=0.5)),
                hovertemplate=f"{cell}<br>Measured: %{{x:.3f}} Ah<br>Predicted: %{{y:.3f}} Ah<extra></extra>",
            ))
        lo = float(min(displayed["measured"].min(), displayed[pred_col].min()))
        hi = float(max(displayed["measured"].max(), displayed[pred_col].max()))
        pad = max((hi - lo) * 0.10, 0.03)
        limits = [lo - pad, hi + pad]
        fig.add_trace(go.Scatter(
            x=limits, y=limits, mode="lines", name="Perfect agreement",
            line=dict(color="#526174", dash="dash", width=2), hoverinfo="skip",
        ))
        fig.update_layout(xaxis_title="Measured capacity (Ah)", yaxis_title="Predicted capacity (Ah)")
        fig.update_xaxes(range=limits, tickformat=".2f", constrain="domain")
        fig.update_yaxes(range=limits, tickformat=".2f", scaleanchor="x", scaleratio=1)
        chart(fig, 480)
        st.caption("Each point is one discharge cycle. Points on the dashed line are exact predictions. "
                   "Above the line = capacity overestimated; below = underestimated. Both axes use the same scale.")

    # ---------------- D. one battery analysis ---------------- #
    section("Explain one prediction", "select a cycle · full discharge features")
    fleet = cycles[bundle.features].mean()

    top_a, top_b, top_c = st.columns([1.05, 1.05, 2.2], vertical_alignment="center")
    with top_a:
        input_mode = st.segmented_control(
            "Input source", ["From dataset", "Manual entry"],
            default="From dataset", label_visibility="collapsed", key="analysis_input",
        ) or "From dataset"

    if input_mode == "Manual entry":
        fields = list(dl.DEFAULT_FEATURES)
        if "duration_s" in bundle.features:
            fields.append("duration_s")
        typed_cols = st.columns(len(fields) + 1, gap="small")
        typed = {
            "mean_voltage_v": typed_cols[0].number_input(
                "Mean voltage (V)", 2.00, 4.50, round(float(fleet["mean_voltage_v"]), 2),
                0.01, format="%.2f"),
            "min_voltage_v": typed_cols[1].number_input(
                "Min voltage (V)", 1.50, 4.50, round(float(fleet["min_voltage_v"]), 2),
                0.01, format="%.2f"),
            "mean_current_a": typed_cols[2].number_input(
                "Mean current (A)", 0.00, 5.00, round(float(fleet["mean_current_a"]), 2),
                0.05, format="%.2f"),
            "max_temp_c": typed_cols[3].number_input(
                "Max temperature (°C)", -10.0, 80.0, round(float(fleet["max_temp_c"]), 1), 0.5),
        }
        if "duration_s" in bundle.features:
            typed["duration_s"] = typed_cols[4].number_input(
                "Discharge duration (s)", 60.0, 20000.0, 3000.0, 60.0)
        rated = float(typed_cols[-1].number_input(
            "Rated capacity (Ah)", 0.50, 5.00, 2.00, 0.05, format="%.2f"))

        if typed["min_voltage_v"] > typed["mean_voltage_v"]:
            st.error("Minimum voltage must be less than or equal to mean voltage.")
            return
        outside = bundle.out_of_range(typed)
        if outside:
            st.warning("Outside the training range: " + ", ".join(dl.FEATURE_INFO[f]["label"] for f in outside)
                       + ". This estimate is an extrapolation.")
        estimated = float(bundle.predict(typed))
        soh = 100.0 * estimated / rated if rated > 0 else float("nan")
        soh_display = soh if math.isfinite(soh) else 0.0
        measured = None
        difference = None
        cell = "this cell"
        row = pd.Series({
            "cycle_index": float("nan"), "capacity_ah": float("nan"),
            "predicted_ah": estimated, "rated_ah": rated, **typed,
        })
        with top_b:
            st.write("")
        st.caption(
            "Enter full discharge summary values. Manual values are not saved or independently validated. "
            "Pulse measurements are not compatible with this model."
        )
    else:
        with top_b:
            valid_cells = sorted(cycles["cell_id"].unique())
            if graph_cell != "All batteries":
                cell = graph_cell
                st.caption(f"Battery {cell} · same as the graph")
            else:
                cell = st.selectbox("Battery ID", valid_cells, index=len(valid_cells) - 1)
        cell_cycles = cycles[cycles["cell_id"].astype(str) == cell].sort_values("cycle_index")
        cycle_options = cell_cycles["cycle_index"].unique().tolist()
        cycle_index = st.selectbox("Discharge cycle to explain", cycle_options,
                                   index=len(cycle_options) - 1, key=f"analysis_cycle_{cell}",
                                   help="Choose a cycle from the graph. Estimates use the validation split described above.")
        row = cell_cycles[cell_cycles["cycle_index"] == cycle_index].iloc[0]
        estimated = float(row["predicted_ah"])
        rated = float(row["rated_ah"])
        soh = 100.0 * estimated / rated if rated and math.isfinite(rated) else float("nan")
        soh_display = soh if math.isfinite(soh) else 0.0
        measured = float(row["capacity_ah"]) if pd.notna(row["capacity_ah"]) else None
        difference = estimated - measured if measured is not None else None

    with top_c:
        cycle_pill = (
            "" if pd.isna(row.get("cycle_index"))
            else pill(f"cycle {int(row['cycle_index'])}", "gray")
        )
        st.html(
            f'<div style="display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap">'
            f'{cycle_pill}{pill(f"rated {rated:.2f} Ah", "blue")}'
            f'{pill(bundle.best_name, "cyan")}</div>'
        )

    gauge_col, stats_col, why_col = st.columns([1, 1.15, 1.5], gap="medium")

    with gauge_col:
        card("Estimated SOH", fmt(soh_display, 1), "%",
             f"capacity-based · rated {rated:.2f} Ah")

    with stats_col:
        st.html(
            f'<div class="cw-card" style="min-height:0;padding:14px 16px">'
            f'<div class="cw-label">Estimated capacity</div>'
            f'<div class="cw-value" style="font-size:1.7rem">{estimated * 1000:,.0f}'
            f'<span class="cw-unit">mAh</span></div>'
            f'<div class="cw-note">measured: '
            f'{(f"{measured * 1000:,.0f} mAh" if measured is not None else "not available")}</div>'
            f'<div style="height:10px"></div>'
            f'<div class="cw-label">Difference</div>'
            f'<div style="font-size:1.15rem;font-weight:650;color:{TEXT};margin-top:4px">'
            f'{(f"{difference * 1000:+,.0f} mAh" if difference is not None else "–")}</div>'
            f'<div class="cw-note">predicted − measured</div></div>'
        )

    # Plain-language explanation, built from the model's own numbers.
    explanation = build_explanation(bundle, row, fleet, cell, estimated, soh_display)
    with why_col:
        st.html(
            f'<div class="cw-card" style="min-height:0;padding:14px 16px">'
            f'<div class="cw-label">What the model uses</div>'
            f'<div style="font-size:.86rem;color:#526174;line-height:1.62;margin-top:8px">'
            f'{explanation}</div></div>'
        )

    # ---------------- E. compact tables ---------------- #
    st.write("")
    table_col, model_col = st.columns([1.6, 1], gap="medium")

    with table_col:
        section("Cells at a glance", "latest cycle per battery")
        view = latest[["cell_id", "capacity_ah", "predicted_ah", "soh_pct"]].copy()
        view.columns = ["Battery", "Measured (Ah)", "Predicted (Ah)", "SOH (%)"]
        st.dataframe(
            view.sort_values("SOH (%)").reset_index(drop=True),
            hide_index=True, width="stretch", height=min(240, 40 + 36 * len(view)),
            column_config={
                "Measured (Ah)": st.column_config.NumberColumn(format="%.3f"),
                "Predicted (Ah)": st.column_config.NumberColumn(format="%.3f"),
                "SOH (%)": st.column_config.NumberColumn("Estimated SOH (%)", format="%.1f"),
            },
        )

    with model_col:
        section("Model comparison", "same held-out batteries")
        table = bundle.metrics.copy()
        st.dataframe(
            table, hide_index=True, width="stretch",
            column_config={
                "MAE (Ah)": st.column_config.NumberColumn(format="%.4f"),
                "RMSE (Ah)": st.column_config.NumberColumn(format="%.4f"),
                "R²": st.column_config.NumberColumn(format="%.3f"),
            },
        )
        st.caption(
            f"Validation: {bundle.split_label}. "
            f"Metrics come from {bundle.n_rows} cycles across {bundle.n_cells} batteries."
        )
        st.caption("Lower MAE and RMSE mean smaller errors. R² compares the predictions with a mean-capacity baseline; "
                   "a negative value means the model performs worse than that baseline on these validation results.")

    with st.expander("Validation details by battery"):
        evaluation = bundle.oof.copy()
        evaluation["absolute_error_ah"] = (evaluation[pred_col] - evaluation["measured"]).abs()
        errors = evaluation.groupby("cell_id").agg(
            Cycles=("measured", "size"),
            **{"MAE (Ah)": ("absolute_error_ah", "mean")},
        ).reset_index().rename(columns={"cell_id": "Battery"})
        st.dataframe(errors, hide_index=True, width="stretch",
                     column_config={"MAE (Ah)": st.column_config.NumberColumn(format="%.4f")})
        st.caption("Each battery contributes many related cycles. Model selection uses the same validation folds; "
                   "a final independent test on additional batteries is still needed.")
        st.download_button("Download held-out predictions (CSV)", evaluation.to_csv(index=False),
                           file_name="CELLWISE_held_out_predictions.csv", mime="text/csv")

    # ---------------- explainability + dataset ---------------- #
    st.write("")
    with st.expander("Why did the model predict this capacity?", expanded=False):
        c1, c2 = st.columns([1.1, 1], gap="medium")
        with c1:
            if bundle.best_name == ml.FOREST:
                section("What the Random Forest relies on", "feature importance")
                imp = bundle.importance.copy()
                imp["label"] = [FEATURE_SHORT_LABELS.get(f, f) for f in imp["feature"]]
                fig = go.Figure(go.Bar(
                    x=imp["importance"], y=imp["label"], orientation="h",
                    marker=dict(color=CYAN), text=imp["importance"], texttemplate="%{text:.0%}",
                    textposition="outside", cliponaxis=False,
                    hovertemplate="%{y}: %{x:.1%}<extra></extra>",
                ))
                fig.update_layout(xaxis_title="Share of model importance", yaxis=dict(autorange="reversed"),
                                  bargap=0.4, showlegend=False)
                fig.update_xaxes(tickformat=".0%", range=[0, 1.12], tickvals=[0, .25, .5, .75, 1])
                chart(fig, 260)
                st.caption(
                    "Importance counts how much each feature reduced prediction error inside "
                    "the forest. It shows what the model uses, not what causes ageing."
                )
            else:
                section("Linear Regression coefficients", "Ah per unit of each feature")
                coef = bundle.coefficients.copy()
                coef["label"] = [FEATURE_SHORT_LABELS.get(f, f) for f in coef["feature"]]
                fig = go.Figure(go.Bar(
                    x=coef["coefficient"], y=coef["label"], orientation="h",
                    marker=dict(color=[GREEN if v > 0 else RED for v in coef["coefficient"]]),
                ))
                fig.update_layout(xaxis_title="Change in capacity per unit", yaxis=dict(autorange="reversed"))
                chart(fig, 260)
                st.caption("Positive means the feature pushes the estimate up; negative pushes it down.")

        with c2:
            section(f"{cell} inputs", "as seen by the model")
            rows = []
            for feature in bundle.features:
                info = dl.FEATURE_INFO[feature]
                rows.append({
                    "Feature": info["label"],
                    "Value": float(row[feature]),
                    "Unit": info["unit"],
                    "Fleet average": float(fleet[feature]),
                })
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                         column_config={
                             "Value": st.column_config.NumberColumn(format="%.3f"),
                             "Fleet average": st.column_config.NumberColumn(format="%.3f"),
                         })
            note(
                "Feature importance and coefficients describe this model's behaviour on this "
                "dataset. They are not proof of a physical cause.",
                "info",
            )

    with st.expander("Dataset and upload", expanded=False):
        st.caption(
            "The dashboard ships with NASA PCoE data: four 18650 cells discharged at ~2 A "
            "until the cut-off, 636 cycles in total. Upload a CSV or .mat file to analyse "
            "your own data."
        )
        uploaded = st.file_uploader("Upload a dataset", type=["csv", "xlsx", "mat"],
                                    key=f"uploader_{st.session_state.get('uploader_version', 0)}")
        upload_signature = (uploaded.name, uploaded.size, hashlib.sha256(uploaded.getvalue()).hexdigest()) if uploaded is not None else None
        if uploaded is not None and upload_signature != st.session_state.get("upload_signature"):
            try:
                loaded = dl.load_uploaded(uploaded)
                st.session_state["uploaded_dataset"] = loaded
                st.session_state["upload_signature"] = upload_signature
                st.session_state.pop("bundle", None)
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not use this file: {exc}")

        if st.button("Back to the NASA dataset", disabled=st.session_state.get("uploaded_dataset") is None):
            st.session_state.pop("uploaded_dataset", None)
            st.session_state.pop("upload_signature", None)
            st.session_state["uploader_version"] = st.session_state.get("uploader_version", 0) + 1
            st.session_state.pop("bundle", None)
            st.rerun()

        tabs = st.tabs(["Cycle table", "Raw measurement"])
        with tabs[0]:
            show = cycles[["cell_id", "cycle_index", "capacity_ah"] + bundle.features].head(200)
            st.dataframe(show, hide_index=True, width="stretch", height=260)
        with tabs[1]:
            if dataset.traces is None or len(dataset.traces) == 0:
                st.info("This dataset has no raw traces, only the cycle summary.")
            else:
                pick_left, pick_right = st.columns(2)
                pick_cell = pick_left.selectbox("Battery", dataset.cells, key="explore_cell")
                cycles_available = sorted(
                    dataset.traces[dataset.traces["cell_id"].astype(str) == pick_cell]["cycle_index"].unique()
                )
                pick_cycle = pick_right.selectbox(
                    "Cycle", cycles_available, index=len(cycles_available) - 1, key="explore_cycle"
                )
                trace = dataset.traces[
                    (dataset.traces["cell_id"].astype(str) == pick_cell)
                    & (dataset.traces["cycle_index"] == pick_cycle)
                ]
                if len(trace):
                    quantity = st.radio("Measurement to plot", ["Voltage", "Current", "Temperature"],
                                        horizontal=True, key="raw_quantity")
                    column, unit, colour = {
                        "Voltage": ("voltage_v", "V", CYAN),
                        "Current": ("current_a", "A", GREEN),
                        "Temperature": ("temperature_c", "°C", AMBER),
                    }[quantity]
                    fig = go.Figure(go.Scatter(
                        x=trace["time_s"], y=trace[column], name=quantity,
                        mode="lines", line=dict(color=colour, width=2.8),
                        hovertemplate=f"Time: %{{x:.1f}} s<br>{quantity}: %{{y:.3f}} {unit}<extra></extra>",
                    ))
                    fig.update_layout(xaxis_title="Elapsed time (s)", yaxis_title=f"{quantity} ({unit})",
                                      showlegend=False)
                    chart(fig, 420)
                else:
                    st.info("No trace stored for that cycle.")

    with st.expander("About the model and its limits", expanded=False):
        st.markdown(
            f"""
**What the model learns.** Each discharge cycle is reduced to four numbers
(mean voltage, minimum voltage, mean current, maximum temperature). The model
learns a mapping from those numbers to the measured capacity in Ah.

**Why two models.** Linear Regression assumes a straight-line relationship and is
easy to read. A Random Forest can bend that relationship, which matters here
because capacity does not fall linearly with voltage. On this dataset the model
with the lower MAE is **{bundle.best_name}** — that tells you which assumption
fits better, not that one algorithm is "more intelligent".

**How it is validated.** `{bundle.split_label}`. With two or more batteries,
whole batteries are separated between training and validation. A single-battery
upload falls back to a random cycle split and cannot test generalisation to a new cell.

**What it cannot do.** It needs a full discharge to measure those four features.
It cannot estimate capacity from a short pulse, and it says nothing about safety.
A cell at 90 % SOH can still be dangerous.
            """
        )
        for warning in bundle.warnings:
            st.caption(f"⚠ {warning}")

        st.divider()
        st.checkbox(
            "Include discharge duration as an input feature",
            key="use_duration",
            help="Off by default. At constant current, duration x current is the capacity, "
                 "so adding it lets the model 'predict' the answer from the discharge itself.",
        )
        st.caption(
            "Enable it and watch the MAE card drop sharply. That is not a better model: at "
            "constant current, duration x current is the capacity, so the model is re-reading "
            "the answer. A rapid test never sees the full discharge time, which is why the "
            "default excludes it."
        )


# =========================================================================== #
# HARDWARE MODE
# =========================================================================== #
def render_hardware_mode() -> None:
    device = st.session_state.get("device")
    selected = st.selectbox("Arduino sketch format", sm.PROFILES,
                            index=sm.PROFILES.index(sm.COMBINED_PROFILE),
                            disabled=device is not None and device.connected,
                            help="Choose the format printed by the sketch already on the ESP32. Disconnect before changing it.")
    render_sensor_mode(selected)


def render_controlled_hardware_mode() -> None:
    """Legacy JSON controls, not exposed during sensor-only circuit bring-up."""
    bundle = None
    note("<b>Device measurements.</b> This interface receives voltage, current and temperature over USB serial. "
         "The full-discharge model is not applied to pulse measurements.")
    section("Device connection", "ESP32 over USB serial")

    ctl2, ctl3, ctl4 = st.columns([2, 1, 1], vertical_alignment="bottom")
    device = st.session_state.get("device")
    if device is not None and device.connected:
        st.caption(f"Active connection: {device.kind}.")
    ports = hw.list_ports()
    with ctl2:
        if ports:
            port = st.selectbox("Port", [p["device"] for p in ports],
                                format_func=lambda d: next(
                                    (f"{p['device']} — {p['description']}" for p in ports if p["device"] == d), d))
        else:
            port = None
            st.selectbox("Port", ["no ports found"], disabled=True)
    with ctl3:
        baud = st.selectbox("Baud", [115200, 230400, 460800], index=0)

    with ctl4:
        if device is None or not device.connected:
            if st.button("Connect", type="primary", width="stretch",
                         disabled=port is None):
                try:
                    new_device = hw.SerialDevice(port, int(baud))
                    new_device.connect()
                    st.session_state.pop("hw_error", None)
                    st.session_state["device"] = new_device
                    st.session_state["hw_buffer"] = []
                    st.session_state["hw_result"] = None
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.session_state["hw_error"] = str(exc)
        else:
            if st.button("Disconnect", width="stretch"):
                device.disconnect()
                st.session_state.pop("device", None)
                st.session_state["hw_buffer"] = []
                st.rerun()

    if st.session_state.get("hw_error"):
        st.error(f"Connection failed: {st.session_state['hw_error']}")

    device = st.session_state.get("device")
    if device is None or not device.connected:
        st.write("")
        st.html(
            '<div class="cw-card" style="text-align:center;padding:34px 18px">'
            '<div style="font-size:.76rem;letter-spacing:.14em;text-transform:uppercase;color:#916D34">'
            'Hardware not connected</div>'
            '<div style="color:#526174;font-size:.86rem;margin-top:8px">'
            'Connect the ESP32 and press Connect to receive real device measurements.</div></div>'
        )
        return

    st.write("")
    live_panel(device, bundle)


def render_sensor_mode(profile: str) -> None:
    section("Live sensor measurements", "ESP32 over USB serial")
    st.caption("Reads the Arduino sketch already on your board. No firmware upload or load-control commands are sent.")
    note("<b>USB sensor check.</b> Keep the battery and load disconnected while the fuse/protection circuit is unfinished. "
         "This view displays sensor readings only; pulse controls are disabled.")
    device = st.session_state.get("device")
    connected = isinstance(device, sm.SensorSerialDevice) and device.connected
    ports = hw.list_ports()
    port_col, baud_col, connect_col, refresh_col = st.columns([2, 1, 1, 1], vertical_alignment="bottom")
    with port_col:
        if ports:
            preferred = next((i for i, p in enumerate(ports) if "USB" in p["description"].upper()), 0)
            port = st.selectbox("Serial port", [p["device"] for p in ports], index=preferred,
                                format_func=lambda value: next(
                                    f"{p['device']} — {p['description']}" for p in ports if p["device"] == value),
                                disabled=connected)
        else:
            port = None
            st.selectbox("Serial port", ["No serial ports detected"], disabled=True)
    with baud_col:
        baud = st.selectbox("Baud rate", [115200, 230400, 460800, 9600], disabled=connected)
    with connect_col:
        if st.button("Disconnect" if connected else "Connect", key="sensor_connect",
                     type="primary", width="stretch", disabled=port is None and not connected):
            if device is not None:
                device.disconnect()
            if connected:
                st.session_state.pop("device", None)
            else:
                try:
                    device = sm.SensorSerialDevice(port, baud, profile)
                    device.connect()
                    st.session_state["device"] = device
                    st.session_state["sensor_samples"] = []
                    st.session_state.pop("sensor_error", None)
                except Exception as exc:
                    st.session_state["sensor_error"] = str(exc)
            st.rerun()
    with refresh_col:
        if st.button("Refresh ports", disabled=connected, width="stretch"):
            st.rerun()
    if st.session_state.get("sensor_error"):
        st.error(st.session_state["sensor_error"])
    if not connected:
        st.info("Select the USB port and press Connect. Close Arduino Serial Monitor first if the port is busy.")
        return
    sensor_panel(device)


@st.fragment(run_every=1)
def sensor_panel(device) -> None:
    samples = st.session_state.setdefault("sensor_samples", [])
    samples.extend(device.poll())
    del samples[:-6000]
    if device.last_error:
        st.error(device.last_error)
    latest = samples[-1] if samples else {}
    if "mosfet_on" in latest:
        if latest["mosfet_on"]:
            st.error("The device reports MOSFET ON. This sensor monitor does not control the load.")
        else:
            st.caption("Device reports MOSFET OFF on GPIO 10.")
    age = time.monotonic() - latest.get("received_monotonic", time.monotonic())
    if not device.connected:
        st.warning("Serial connection lost. The displayed measurements are the last received values.")
    elif samples and age > 5:
        st.warning(f"No new sensor sample for {age:.0f} seconds. The values below are the last received readings.")
    else:
        st.caption(f"Receiving on {device.port} · {device.baud} baud · {len(samples):,} samples in this session")
    cols = st.columns(4, gap="medium")
    readings = [
        ("ADS1115 A0 voltage", "adc_voltage_v", "V", "ADC input; no battery divider scaling applied", 6),
        ("INA226 bus voltage", "bus_voltage_v", "V", "Reported by the INA226 sketch", 4),
        ("INA226 current", "current_a", "A", "Reported current; mA converted to A", 6),
        ("Temperature", "temperature_c", "°C",
         "Sensor not connected / no reading received" if latest.get("temperature_c") is None else "Received sensor temperature", 1),
    ]
    for col, (label, key, unit, description, digits) in zip(cols, readings):
        with col:
            card(label, fmt(latest.get(key), digits), unit, description)
    st.caption("Only received sensor readings appear here. Pulse simulations and synthetic reuse classifications "
               "are excluded from these measurements. No SOH is inferred from the ADC voltage alone.")
    if samples:
        frame = pd.DataFrame(samples)
        available = [(label, key, unit) for label, key, unit, _, _ in readings
                     if key in frame and frame[key].notna().any()]
        if available:
            label = st.selectbox("Measurement to plot", [r[0] for r in available], key="sensor_plot")
            _, column, unit = next(r for r in available if r[0] == label)
            frame["elapsed_s"] = (frame["timestamp_ms"] - samples[0]["timestamp_ms"]) / 1000
            fig = go.Figure(go.Scatter(x=frame["elapsed_s"], y=frame[column], mode="lines+markers",
                                       marker=dict(size=4), line=dict(color=CYAN, width=2.5),
                                       name=label, connectgaps=False,
                                       hovertemplate=f"Time: %{{x:.1f}} s<br>{label}: %{{y:.6f}} {unit}<extra></extra>"))
            fig.update_layout(xaxis_title="Time since first displayed sample (s)",
                              yaxis_title=f"{label} ({unit})", showlegend=False)
            chart(fig, 420)
        export = frame.drop(columns=["received_monotonic", "type"], errors="ignore")
        st.download_button("Download sensor readings (CSV)", export.to_csv(index=False),
                           file_name="CELLWISE_sensor_readings.csv", mime="text/csv", on_click="ignore")
    else:
        st.info("Port open. Waiting for a complete sensor reading; check the selected sketch format and baud rate.")
    with st.expander("Raw serial output"):
        st.caption("Unmodified device text. Any SIMULATED values in this log are not live measurements.")
        st.code("\n".join(device.raw_lines()) or "Waiting for serial text…", language="text")


@st.fragment(run_every=0.6)
def live_panel(device, bundle) -> None:
    buffer = st.session_state.setdefault("hw_buffer", [])
    result = st.session_state.get("hw_result")

    for message in device.poll():
        kind = message.get("type")
        if kind == "telemetry":
            buffer.append(message)
            del buffer[:-6000]
        elif kind == "event" and message.get("event") == "TEST_COMPLETE":
            finish_test(device, bundle)
        elif kind == "event" and message.get("event") == "FAULT":
            st.session_state["test_running"] = False
            st.error(f"Device fault: {message.get('message', 'unknown')}. The load is off.")
        elif kind == "ack" and message.get("status") == "rejected":
            st.toast(f"Device rejected the command: {message.get('detail', '')}", icon="⚠️")

    # The ESP32 drops the load if no command arrives within its timeout, so a
    # heartbeat is required during a test. This is liveness, not safety.
    if st.session_state.get("test_running"):
        last = st.session_state.get("last_ping", 0.0)
        if time.time() - last > 0.9:
            try:
                device.ping()
                st.session_state["last_ping"] = time.time()
            except Exception:  # noqa: BLE001
                pass

    latest = buffer[-1] if buffer else {}
    connected = device.connected
    stale = device.seconds_since_rx() > (hw.SAFETY_LIMITS["comms_timeout_ms"] / 1000.0)

    status = pill(
        "connected" if connected and not stale else ("link silent" if connected else "disconnected"),
        "green" if connected and not stale else "red",
    )
    st.html(
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">'
        f'<span style="font-size:.72rem;letter-spacing:.12em;color:{MUTED};font-weight:600">'
        f'{device.kind}</span>{status}</div>'
    )

    readings = st.columns(3, gap="medium")
    with readings[0]:
        card("Cell voltage", fmt(latest.get("voltage_v"), 3), "V",
             f"state: {latest.get('test_state', 'IDLE')}", CYAN)
    with readings[1]:
        card("Current", fmt(latest.get("current_a"), 3), "A",
             "MOSFET load current", BLUE)
    with readings[2]:
        card("Temperature", fmt(latest.get("temperature_c"), 1), "°C",
             "DS18B20 on the cell", AMBER)

    st.write("")
    left, right = st.columns([1.9, 1], gap="medium")

    with left:
        section("Voltage versus time", "live")
        if len(buffer) > 1:
            frame = pd.DataFrame(buffer)
            elapsed = pd.to_numeric(frame["elapsed_ms"], errors="coerce").fillna(0.0)
            if elapsed.max() > 0:
                frame["t"] = elapsed / 1000.0
            else:
                stamps = pd.to_numeric(frame.get("timestamp_ms"), errors="coerce").fillna(0.0)
                frame["t"] = (stamps - stamps.min()) / 1000.0
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=frame["t"], y=frame["voltage_v"], mode="lines", name="Voltage",
                line=dict(color=CYAN, width=2.8),
                hovertemplate="t=%{x:.1f}s<br>%{y:.3f} V<extra></extra>",
            ))
            fig.add_hline(y=hw.SAFETY_LIMITS["min_cell_voltage_v"],
                          line=dict(color=RED, width=1, dash="dot"),
                          annotation_text="cut-off", annotation_position="bottom right",
                          annotation_font=dict(size=13, color=RED))
            fig.update_layout(xaxis_title="Elapsed (s)", yaxis_title="Voltage (V)")
            chart(fig, 260)
        else:
            empty_chart("Waiting for telemetry…", 260)

    with right:
        section("Test control", "")
        params = hw.TestParams(
            cell_id=st.text_input("Cell ID", value="CELL-001"),
            rated_capacity_ah=st.number_input("Rated capacity (Ah)", 0.5, 5.0, 2.5, 0.05),
        )
        p1, p2 = st.columns(2)
        params.pulse_current_a = p1.number_input("Pulse current (A)", 0.05, 1.5, 1.0, 0.05)
        params.pulse_duration_s = p2.number_input("Pulse duration (s)", 2.0, 30.0, 15.0, 1.0)
        params.rest_after_s = st.number_input("Rest after pulse (s)", 5.0, 120.0, 20.0, 5.0)

        running = bool(st.session_state.get("test_running"))
        confirm = st.checkbox("Wiring and limits checked", value=False, disabled=running)
        b1, b2 = st.columns(2)
        if b1.button("Start test", type="primary", width="stretch",
                     disabled=running or not confirm or bool(params.problems())):
            start_test(device, params)
        if b2.button("Stop test", width="stretch", disabled=not running):
            try:
                device.stop_test()
                st.session_state["test_running"] = False
            except Exception as exc:  # noqa: BLE001
                st.error(str(exc))
        for problem in params.problems():
            st.caption(f"⚠ {problem}")

    if result:
        st.write("")
        section("Result", f"{result['cell_id']} · {result['test_id']}")
        features = result["features"]
        r1, r2, r3 = st.columns(3, gap="medium")
        with r1:
            card("Mean pulse voltage", fmt(features["mean_voltage_v"], 3), "V", "loaded samples only")
        with r2:
            card("Mean pulse current", fmt(features["mean_current_a"], 3), "A", "loaded samples only")
        with r3:
            card("Pulse SOH", "Not estimated", "", "full-discharge model does not accept pulse data")
        note("No capacity or SOH is inferred from the discharge-trained model. "
             "Pair pulse tests with reference capacity measurements to calibrate this step.")


def start_test(device, params: hw.TestParams) -> None:
    test_id = "T" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    try:
        device.start_test(params, test_id)
        st.session_state["hw_buffer"] = []
        st.session_state["hw_result"] = None
        st.session_state["test_params"] = params
        st.session_state["test_id"] = test_id
        st.session_state["test_running"] = True
        st.session_state["last_ping"] = 0.0
        st.rerun()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not start the test: {exc}")


def finish_test(device, bundle) -> None:
    buffer = st.session_state.get("hw_buffer", [])
    params: hw.TestParams | None = st.session_state.get("test_params")
    st.session_state["test_running"] = False
    if not buffer or params is None:
        return
    try:
        features = hw.pulse_features(buffer)
    except Exception as exc:  # noqa: BLE001
        st.session_state["hw_result"] = None
        st.session_state["hw_error"] = f"feature extraction failed: {exc}"
        return

    st.session_state["hw_result"] = {
        "cell_id": params.cell_id,
        "test_id": st.session_state.get("test_id", ""),
        "features": features,
    }
    st.rerun(scope="app")


def phase2_report(dataset: dl.Dataset, bundle: ml.ModelBundle) -> str:
    lines = [
        "# CELLWISE — Phase 2 review notes", "",
        "## Project objective", "",
        "Develop a device that estimates capacity-based battery state of health from a short controlled discharge pulse.",
        "The dashboard evaluates capacity estimation using full-discharge summaries.", "",
        "## Analysis method", "",
        "- Dataset loading and feature extraction.",
        "- Linear Regression and Random Forest capacity estimation.",
        "- Validation with battery groups separated where multiple cells are available.",
        "- Capacity-based SOH calculated relative to rated capacity.", "",
        "## Evidence from the active dataset", "",
        f"Source: {dataset.source}",
        f"Synthetic data: {'yes — these metrics are illustrative only' if dataset.is_synthetic else 'no'}",
        f"Usable data: {bundle.n_cells} batteries, {bundle.n_rows} cycles.",
        f"Validation: {bundle.split_label}.", "",
        "| Model | MAE (Ah) | RMSE (Ah) | R² |", "|---|---:|---:|---:|",
    ]
    for _, row in bundle.metrics.iterrows():
        lines.append(f"| {row['Model']} | {row['MAE (Ah)']:.4f} | {row['RMSE (Ah)']:.4f} | {row['R²']:.3f} |")
    lines += [
        "", "Inputs: " + ", ".join(dl.FEATURE_INFO[f]["label"].lower() for f in bundle.features) + ".",
        ("Discharge duration is ENABLED for a leakage demonstration; these are not the default baseline results."
         if "duration_s" in bundle.features else
         "Full discharge duration is excluded because it reveals capacity under constant current."),
        "SOH (%) = estimated capacity (Ah) / rated capacity (Ah) × 100.", "",
        "## What these results establish", "",
        "The software estimates capacity retrospectively from full discharge summaries. The errors above belong to that task.",
        "They do not establish rapid pulse-test accuracy. The same folds are used to compare models, so the winning model's score is exploratory rather than an independent final test.",
        "A small number of batteries limits generalisation. Repeated cycles from one battery are not independent new batteries.",
        *[f"- {warning}" for warning in bundle.warnings], "",
        "## Suggested demonstration (3–4 minutes)", "",
        "1. Open Project overview and explain the objective and analysis method.",
        "2. Open Dataset validation, compare the two models and explain why a whole battery is held out.",
        "3. Select a battery and cycle, then compare the measured and predicted capacity.",
        "4. Explain the model error and the difference between full-discharge and pulse measurements.", "",
        "## A concise opening statement", "",
        "> Our proposed device will estimate battery state of health using a short electrical pulse. "
        "This dashboard compares capacity models on an existing ageing dataset using full-discharge summaries. "
        "Its held-out predictions evaluate that dataset task, rather than short-pulse accuracy.", "",
        "## References", "",
        "- NASA Li-ion Battery Aging Datasets: https://data.nasa.gov/dataset/li-ion-battery-aging-datasets",
        "- NASA PCoE repository: https://www.nasa.gov/intelligent-systems-division/discovery-and-systems-health/pcoe/pcoe-data-set-repository/", "",
        "Capacity-based SOH describes charge storage. It does not certify a battery as safe for reuse.",
    ]
    return "\n".join(lines)


def offline_report(dataset: dl.Dataset, bundle: ml.ModelBundle) -> str:
    """A self-contained review handout; charts work without an internet connection."""
    pred_col = "forest" if bundle.best_name == ml.FOREST else "linear"
    cells = sorted(bundle.oof["cell_id"].astype(str).unique())
    columns = min(2, len(cells))
    rows = math.ceil(len(cells) / columns)
    fig = go.Figure().set_subplots(rows=rows, cols=columns,
                                   subplot_titles=[escape(cell) for cell in cells],
                                   vertical_spacing=min(.12, .6 / rows))
    for i, cell in enumerate(cells):
        part = bundle.oof[bundle.oof["cell_id"].astype(str) == cell].sort_values("cycle_index")
        for column, label, dash in [("measured", "measured", "solid"),
                                     (pred_col, "predicted", "dash")]:
            fig.add_trace(go.Scatter(
                x=part["cycle_index"], y=part[column], name=label.capitalize(),
                legendgroup=label, showlegend=i == 0,
                line=dict(color=CYAN if label == "measured" else AMBER, width=2, dash=dash),
                hovertemplate=f"{escape(cell)} {label}<br>Cycle %{{x}}<br>%{{y:.3f}} Ah<extra></extra>",
            ), row=i // columns + 1, col=i % columns + 1)
    fig.update_layout(template="plotly_white", height=max(400, rows * 310), font=dict(size=14),
                      legend=dict(orientation="h", y=1.12), margin=dict(l=65, r=25, t=70, b=65))
    fig.update_xaxes(title_text="Discharge cycle", nticks=5, automargin=True)
    fig.update_yaxes(title_text="Capacity (Ah)", tickformat=".2f", automargin=True)
    graph = fig.to_html(full_html=False, include_plotlyjs=True,
                        config={"displaylogo": False, "responsive": True})
    metrics = bundle.metrics.to_html(index=False, border=0, float_format=lambda v: f"{v:.4f}")
    notes = escape(phase2_report(dataset, bundle))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CELLWISE — Phase 2 review</title><style>
body {{ font:16px/1.65 'Segoe UI',sans-serif; color:#202D3D; background:#F5F6F8; margin:0; }}
main {{ max-width:1040px; margin:32px auto; padding:32px; background:white; border:1px solid #DCE2E8; }}
h1 {{ font-size:30px; margin-bottom:8px; }} h2 {{ font-size:21px; margin-top:30px; }}
.muted {{ color:#526174; }} .scope {{ padding:16px; background:#EDF1F5; border-left:3px solid #355D7D; }}
table {{ border-collapse:collapse; width:100%; }} th,td {{ padding:12px; border-bottom:1px solid #DCE2E8; text-align:left; }}
pre {{ white-space:pre-wrap; font:inherit; overflow-wrap:anywhere; }}
@media(max-width:700px) {{ main {{ margin:0; padding:18px; }} }}
@media print {{ body {{ background:white; }} main {{ margin:0; padding:0; border:0; }} }}
</style></head><body><main>
<p class="muted">CELLWISE / PHASE 2 OF 3</p><h1>Battery state of health estimation</h1>
<p class="scope">These results evaluate capacity estimation from full-discharge data.
They do not establish short-pulse health prediction accuracy.</p>
<h2>Model evaluation</h2><p>{bundle.n_rows} usable cycles across {bundle.n_cells} batteries.
Validation: {escape(bundle.split_label)}. Source: {escape(dataset.source)}.</p>
{metrics}<p class="muted">MAE and RMSE are errors in Ah; lower is better. R² is a comparison with a mean-capacity baseline,
not a percentage accuracy. Model selection uses these same validation folds.</p>
<h2>Measured and predicted capacity</h2><p>Solid lines show measured capacity; dashed lines show held-out predictions.
Click a legend entry to hide a line; double-click to isolate it.</p>{graph}
<h2>Review notes</h2><pre>{notes}</pre>
<p class="muted">This file includes the chart library and opens offline. Use the browser Print command to save a PDF.</p>
</main></body></html>"""


def render_overview() -> None:
    dataset = current_dataset()
    if dataset is None:
        dataset = dl.demo_dataset()
        st.session_state["dataset_cache"] = dataset
    bundle = current_bundle(dataset, list(dl.DEFAULT_FEATURES))
    section("Battery health analysis", "dataset, models and evaluation")
    if dataset.is_synthetic:
        note("<b>Synthetic dataset active.</b> No measured dataset is loaded. "
             "The model results on this page demonstrate software behaviour only.", "warn")
    st.markdown(
        "The proposed device applies a short controlled load, records the battery’s electrical response, "
        "and uses a calibrated model to estimate state of health. This dashboard explores capacity "
        "estimation using recorded full-discharge data."
    )
    cols = st.columns(4, gap="medium")
    with cols[0]:
        card("Batteries in dataset", dataset.n_cells, note="existing dataset, not tests on our device")
    with cols[1]:
        card("Discharge records", f"{bundle.n_rows:,}", note="full discharge cycles")
    with cols[2]:
        card("Best validation MAE", fmt(bundle.best_metrics.get("MAE (Ah)"), 3), "Ah",
             "discharge-based estimate only")
    with cols[3]:
        card("Models compared", "2", note="Linear Regression and Random Forest")
    st.caption(f"Active data: {dataset.source}. Model errors are calculated from held-out predictions.")
    st.caption(
        f"The {bundle.best_name} baseline has an average absolute error of "
        f"{bundle.best_metrics['MAE (Ah)'] * 1000:.0f} mAh on held-out cycles. "
        "This error describes the full-discharge task; it does not measure pulse-test accuracy."
    )

    section("Proposed measurement workflow", "short electrical pulse method")
    steps = [
        ("01 / EXCITE", "Apply a short pulse", "A controlled load draws current for a defined time."),
        ("02 / RECORD", "Capture the response", "Measure voltage, current and temperature before, during and after the pulse."),
        ("03 / EXTRACT", "Describe the response", "Calculate the voltage step, apparent resistance and recovery behaviour."),
        ("04 / ESTIMATE", "Calibrate against capacity", "Learn SOH from paired pulse and reference-capacity data."),
    ]
    for col, (index, title, body) in zip(st.columns(4, gap="medium"), steps):
        with col:
            st.html(f'<div class="cw-step"><small>{index}</small><strong>{title}</strong><p>{body}</p></div>')

    left, right = st.columns([1.15, 1], gap="large")
    with left:
        section("Analysis workflow")
        st.table(pd.DataFrame([
            {"Step": "Input", "Method": "Full-discharge voltage, current and temperature summaries"},
            {"Step": "Model", "Method": "Linear Regression and Random Forest"},
            {"Step": "Validation", "Method": bundle.split_label},
            {"Step": "Output", "Method": "Estimated capacity (Ah) and capacity-based SOH (%)"},
        ]), hide_index=True, width="stretch")
    with right:
        section("How to interpret the results")
        st.markdown(
            "**Dataset validation** tests capacity estimation using full discharge summaries. "
            "It establishes a software baseline.\n\n"
            "**Capacity-based SOH** expresses the estimated capacity as a percentage of rated capacity. "
            "Held-out errors show how closely the model reproduces measured capacities."
        )
    note("<b>Scope of this review:</b> the current model estimates capacity from full discharge summaries. "
         "These results do not evaluate SOH prediction from a short pulse.")
    with st.expander("Presentation notes"):
        st.markdown(
            "1. Explain the objective and analysis method.\n"
            "2. Show dataset predictions and the error on held-out batteries.\n"
            "3. Select a battery and cycle to explain one prediction.\n"
            "4. Explain the error metrics and the scope of the full-discharge model."
        )
    section("Evaluation handout", "save before your presentation")
    st.caption("The HTML report includes model results, interactive graphs and review notes. "
               "It opens in a browser without internet and can be printed to PDF.")
    st.download_button("Download offline review report", lambda: offline_report(dataset, bundle),
                       file_name="CELLWISE_phase2_review.html", mime="text/html", on_click="ignore")
    st.download_button("Download review notes", phase2_report(dataset, bundle),
                       file_name="CELLWISE_phase2_review.md", mime="text/markdown")
    st.caption("Dataset reference: [NASA Li-ion Battery Aging Datasets](https://data.nasa.gov/dataset/li-ion-battery-aging-datasets).")


# =========================================================================== #
# Bottom bar + route
# =========================================================================== #
if mode == "Project overview":
    render_overview()
elif mode == "Dataset validation":
    render_dataset_mode()
else:
    render_hardware_mode()

st.html(
    f'<div style="margin-top:28px;padding-top:14px;border-top:1px solid {BORDER};'
    f'font-size:.74rem;color:{DIM}">CELLWISE · Phase 2 software prototype · '
    'Capacity-based SOH describes charge storage, not a safety certification.</div>'
)
