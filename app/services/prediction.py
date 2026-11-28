"""Prediction module (Phase 2, weeks 4 and 5): a scikit-learn model of a
unit's annual CO2 emissions, plus sensitivity and scenario analysis.

Target
------
``co2_mass``: the CO2 a unit emits in a reporting year (short tons), a
regression target. Unit-years that did not report CO2 are left out; a blank
is never treated as 0.

Features and target leakage
---------------------------
A feature must be something known *before* the emissions are counted and must
not be computed from them:

    used      gross_load (electricity generated), operating_time (hours
              running), primary_fuel, unit_type, has an SO2 / NOx /
              particulate control
    excluded  heat_input: for many gas- and oil-fired units EPA calculates
              CO2 *from* heat input times a fuel factor (40 CFR Part 75,
              appendix G), so it is the answer in disguise. With it, a random
              forest reached R2 = 0.996 on 2025 while ignoring electricity
              entirely (a +10% gross-load scenario changed CO2 by 0%);
              so2_mass, nox_mass (measured with CO2: other outcomes, not
              causes); co2_intensity, heat_rate and the TRACI impacts
              (calculated from CO2 or heat input); facility and unit IDs (the
              model would memorise plants); reporting_year (the test year
              lies outside the training years)

Chronological split
-------------------
Years with enough data (at least a quarter of a typical year's records) are
ordered: the latest is the test year, the one before is the validation year,
and every earlier year trains the models. Years with little data, or between
the validation and test years, are set aside and reported. A random split
would let the model see the future of the very units it is tested on.

Models
------
A baseline that always predicts the training mean, ridge (linear)
regression, a decision tree and a random forest, each in a scikit-learn
Pipeline that fills missing feature values with the training median and
one-hot encodes categories, so nothing from validation or test leaks into
the preprocessing. The model with the lowest validation RMSE is chosen; the
test year is used once, to report how well every model generalises.

Sensitivity (OVAT) and scenarios
--------------------------------
One variable at a time: a baseline unit is held fixed while one feature
steps from below to above its training range, so the curve shows the model's
behaviour and marks where it is extrapolating. A scenario multiplies
features ("gross load +10%") for one unit or the whole test-year fleet and
reports (scenario - baseline) / baseline x 100%, with warnings for values
outside the training range.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
import sklearn
from flask import current_app
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeRegressor
from sqlalchemy import select
from werkzeug.datastructures import MultiDict

from app import db
from app.models import ModelRun
from app.services.analysis import add_indicators, load_units, parse_analysis

TARGET = "co2_mass"
TARGET_LABEL = "CO₂ emitted in a year"
TARGET_UNIT = "short tons"
NUMERIC = ["gross_load", "operating_time"]
CATEGORICAL = ["primary_fuel", "unit_type", "has_so2_control", "has_nox_control", "has_pm_control"]
FEATURES = NUMERIC + CATEGORICAL

FEATURE_INFO = {
    "gross_load": ("Electricity generated", "MWh"),
    "operating_time": ("Hours running", "hours"),
    "primary_fuel": ("Primary fuel", ""),
    "unit_type": ("Unit type", ""),
    "has_so2_control": ("Has SO₂ control equipment", "yes/no"),
    "has_nox_control": ("Has NOx control equipment", "yes/no"),
    "has_pm_control": ("Has particulate (dust) control", "yes/no"),
}
EXCLUDED = {
    "heat_input": "EPA calculates CO₂ from heat input for many units, so it is the answer in disguise "
                  "(with it: R² 0.996, and electricity generated stopped mattering at all)",
    "so2_mass, nox_mass": "measured at the same time as CO₂: other outcomes, not causes",
    "co2_intensity, TRACI impacts": "calculated from CO₂ itself: using them would leak the answer",
    "heat_rate": "built from heat input, which is excluded for the same reason",
    "facility and unit IDs": "the model would memorise plants instead of learning general patterns",
    "reporting_year": "the test year is later than every training year, so a year feature cannot generalise",
}

MODEL_NAMES = {
    "baseline": "Baseline (always predicts the training average)",
    "ridge": "Ridge regression (linear)",
    "tree": "Decision tree",
    "forest": "Random forest",
}
HOURS_IN_LEAP_YEAR = 8784
MIN_YEAR_SHARE = 0.25  # a year needs this share of a typical year's records
MAPE_FLOOR = 1000  # % errors only for unit-years that emitted at least this many tons

SCENARIOS = {
    "load_up_10": ("Increase gross load by 10%", {"gross_load": 10}),
    "load_down_5": ("Reduce gross load by 5%", {"gross_load": -5}),
    "hours_down_10": ("Run 10% fewer hours", {"operating_time": -10}),
}


class PredictionError(ValueError):
    """A problem to show the user (no model yet, too little data, bad input)."""


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


def _flag(values: pd.Series) -> pd.Series:
    text = values.fillna("").astype(str).str.strip()
    return np.where(text != "", "yes", "no")


def prepare(units: pd.DataFrame) -> pd.DataFrame:
    """Unit-years with the features and target; rows without a reported
    target are dropped (missing feature values are kept and imputed later)."""
    frame = pd.DataFrame({
        "unit_key": units["unit_key"], "facility_id": units["facility_id"],
        "facility_name": units["facility_name"], "state_code": units["state_code"],
        "epa_unit_id": units["epa_unit_id"], "reporting_year": units["reporting_year"].astype(int),
        TARGET: units[TARGET],
        # Not a feature: shown when explaining units that report steam, not electricity.
        "steam_load": pd.to_numeric(units["steam_load"], errors="coerce") if "steam_load" in units else np.nan,
    }, index=units.index)
    for name in NUMERIC:
        frame[name] = pd.to_numeric(units[name], errors="coerce").astype("float64")
    for name in ("primary_fuel", "unit_type"):
        text = units[name].fillna("").astype(str).str.strip()
        frame[name] = text.where(text != "", "(not reported)")
    frame["has_so2_control"] = _flag(units.get("so2_control", pd.Series(index=units.index, dtype=object)))
    frame["has_nox_control"] = _flag(units.get("nox_control", pd.Series(index=units.index, dtype=object)))
    frame["has_pm_control"] = _flag(units.get("pm_control", pd.Series(index=units.index, dtype=object)))
    return frame[frame[TARGET].notna()].reset_index(drop=True)


def load_data(args: Optional[MultiDict] = None) -> tuple[pd.DataFrame, dict]:
    """All unit-years the filters select, prepared for modelling."""
    args = args or MultiDict()
    analysis = parse_analysis(args)
    if analysis.errors:
        raise PredictionError(" ".join(analysis.errors))
    filters = {k: v for k, v in args.items() if v}
    return prepare(add_indicators(load_units(analysis.search))), filters


def chronological_split(frame: pd.DataFrame) -> dict[str, Any]:
    """Train on earlier years, validate on the next, test on the latest."""
    counts = frame["reporting_year"].value_counts().sort_index()
    if counts.empty:
        raise PredictionError("There is no data with reported CO₂ to train on.")
    typical = float(counts.median())
    eligible = sorted(int(y) for y, n in counts.items() if n >= MIN_YEAR_SHARE * typical)
    if len(eligible) < 3:
        raise PredictionError(
            "A chronological split needs at least three years with enough data "
            f"(found {', '.join(map(str, eligible)) or 'none'})."
        )
    test, validation = eligible[-1], eligible[-2]
    train = [y for y in eligible if y < validation]
    set_aside = sorted(int(y) for y in counts.index if int(y) not in eligible)
    return {
        "train_years": train, "validation_year": validation, "test_year": test,
        "set_aside_years": set_aside, "mode": "automatic",
        "set_aside_reason": {str(y): f"only {int(counts[y])} records (a typical year has {int(typical)})"
                             for y in set_aside},
        "records": {str(int(y)): int(n) for y, n in counts.items()},
    }


MIN_YEAR_RECORDS = 20  # a year chosen by hand needs at least this many records


def parse_years(form: MultiDict) -> Optional[dict[str, Any]]:
    """Years chosen on the page (``train_years`` checkboxes, ``validation_year``,
    ``test_year``); None means "choose automatically"."""
    if (form.get("mode") or "auto") == "auto":
        return None
    try:
        train = sorted({int(y) for y in form.getlist("train_years") if str(y).strip()})
        validation = int(form.get("validation_year") or 0)
        test = int(form.get("test_year") or 0)
    except ValueError:
        raise PredictionError("Years must be whole numbers.")
    if not train or not validation or not test:
        raise PredictionError("Pick at least one training year, a validation year and a test year.")
    return {"train": train, "validation": validation, "test": test}


def chosen_split(frame: pd.DataFrame, years: dict[str, Any]) -> dict[str, Any]:
    """A split the user picked, checked so it stays chronological."""
    counts = frame["reporting_year"].value_counts().sort_index()
    train, validation, test = years["train"], years["validation"], years["test"]
    if validation in train or test in train or validation == test:
        raise PredictionError("Each year can be used once: training, validation and test years must all differ.")
    if max(train) >= validation or validation >= test:
        raise PredictionError(
            "Keep it chronological: every training year must come before the validation year, and the "
            "validation year before the test year. Otherwise the model would learn from the future it is tested on.")
    for year in [*train, validation, test]:
        n = int(counts.get(year, 0))
        if n < MIN_YEAR_RECORDS:
            raise PredictionError(f"{year} has only {n} records with reported CO₂; pick years with at least {MIN_YEAR_RECORDS}.")
    used = {*train, validation, test}
    set_aside = sorted(int(y) for y in counts.index if int(y) not in used)
    return {
        "train_years": train, "validation_year": validation, "test_year": test, "mode": "chosen",
        "set_aside_years": set_aside,
        "set_aside_reason": {str(y): f"not chosen ({int(counts[y])} records)" for y in set_aside},
        "records": {str(int(y)): int(n) for y, n in counts.items()},
    }


def _parts(frame: pd.DataFrame, split: dict) -> dict[str, pd.DataFrame]:
    years = frame["reporting_year"]
    return {
        "train": frame[years.isin(split["train_years"])],
        "validation": frame[years == split["validation_year"]],
        "test": frame[years == split["test_year"]],
    }


# ---------------------------------------------------------------------------
# Models and metrics
# ---------------------------------------------------------------------------


def candidates() -> dict[str, Pipeline]:
    """The baseline and three scikit-learn models, each with its preprocessing."""
    def pipeline(model):
        pre = ColumnTransformer([
            ("numbers", Pipeline([("fill", SimpleImputer(strategy="median")),
                                  ("scale", StandardScaler())]), NUMERIC),
            ("categories", OneHotEncoder(handle_unknown="ignore", min_frequency=10), CATEGORICAL),
        ])
        return Pipeline([("prepare", pre), ("model", model)])

    return {
        "baseline": pipeline(DummyRegressor(strategy="mean")),
        "ridge": pipeline(Ridge(alpha=1.0)),
        "tree": pipeline(DecisionTreeRegressor(max_depth=10, min_samples_leaf=20, random_state=0)),
        "forest": pipeline(RandomForestRegressor(n_estimators=120, min_samples_leaf=5,
                                                 n_jobs=-1, random_state=0)),
    }


def metrics(actual: pd.Series, predicted: np.ndarray) -> dict[str, Optional[float]]:
    """MAE, RMSE and R² on every row; MAPE on rows of at least MAPE_FLOOR tons."""
    actual = np.asarray(actual, dtype="float64")
    out = {
        "n": int(len(actual)),
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(math.sqrt(mean_squared_error(actual, predicted))),
        "r2": float(r2_score(actual, predicted)) if len(actual) > 1 else None,
    }
    big = actual >= MAPE_FLOOR
    out["mape"] = float(np.mean(np.abs((actual[big] - predicted[big]) / actual[big])) * 100) if big.any() else None
    out["mape_rows"] = int(big.sum())
    return out


def _params(pipeline: Pipeline) -> dict[str, Any]:
    params = pipeline.named_steps["model"].get_params()
    return {k: v for k, v in params.items() if isinstance(v, (int, float, str, bool)) or v is None}


def _ranges(train: pd.DataFrame) -> dict[str, Any]:
    ranges = {}
    for name in NUMERIC:
        values = train[name].dropna()
        ranges[name] = {"min": float(values.min()), "max": float(values.max()),
                        "median": float(values.median())} if len(values) else None
    for name in CATEGORICAL:
        ranges[name] = sorted(train[name].dropna().astype(str).unique().tolist())
    return ranges


def _importance(pipeline: Pipeline, part: pd.DataFrame) -> list[dict[str, Any]]:
    """How much the validation error grows when one feature is shuffled."""
    sample = part.sample(n=min(len(part), 1500), random_state=0) if len(part) > 1500 else part
    if len(sample) < 5:
        return []
    result = permutation_importance(pipeline, sample[FEATURES], sample[TARGET],
                                    scoring="neg_root_mean_squared_error", n_repeats=3, random_state=0)
    rows = [{"feature": f, "label": FEATURE_INFO[f][0], "importance": float(m)}
            for f, m in zip(FEATURES, result.importances_mean)]
    return sorted(rows, key=lambda r: r["importance"], reverse=True)


def train(args: Optional[MultiDict] = None, years: Optional[dict[str, Any]] = None) -> ModelRun:
    """Train every candidate, choose by validation RMSE, save the chosen
    pipeline with joblib and its metadata in model_runs. ``years`` (from
    parse_years) overrides the automatic chronological split."""
    frame, filters = load_data(args)
    split = chosen_split(frame, years) if years else chronological_split(frame)
    parts = _parts(frame, split)
    if len(parts["train"]) < 20:
        raise PredictionError("Fewer than 20 training records; load more years of data.")

    results: dict[str, dict] = {}
    fitted: dict[str, Pipeline] = {}
    for name, pipeline in candidates().items():
        pipeline.fit(parts["train"][FEATURES], parts["train"][TARGET])
        fitted[name] = pipeline
        results[name] = {
            "label": MODEL_NAMES[name],
            "train": metrics(parts["train"][TARGET], pipeline.predict(parts["train"][FEATURES])),
            "validation": metrics(parts["validation"][TARGET], pipeline.predict(parts["validation"][FEATURES])),
            "test": metrics(parts["test"][TARGET], pipeline.predict(parts["test"][FEATURES])),
        }
    best = min((n for n in results if n != "baseline"), key=lambda n: results[n]["validation"]["rmse"])
    importance = _importance(fitted[best], parts["validation"])

    folder = Path(current_app.config["MODEL_FOLDER"])
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = folder / f"co2-model-{stamp}.joblib"
    joblib.dump({"pipeline": fitted[best], "features": FEATURES, "target": TARGET}, path)

    run = ModelRun(
        target=TARGET, best_model=best, file_path=str(path),
        train_years=",".join(map(str, split["train_years"])),
        validation_year=split["validation_year"], test_year=split["test_year"],
        rows_json=json.dumps({**{k: int(len(v)) for k, v in parts.items()}, "split": split}),
        features_json=json.dumps({"numeric": NUMERIC, "categorical": CATEGORICAL, "excluded": EXCLUDED,
                                  "importance": importance}),
        metrics_json=json.dumps(results),
        params_json=json.dumps({name: _params(p) for name, p in fitted.items()}),
        ranges_json=json.dumps(_ranges(parts["train"])),
        filters_json=json.dumps(filters),
        library_version=f"scikit-learn {sklearn.__version__}",
    )
    db.session.add(run)
    db.session.commit()
    _cache.clear()
    _profiles.clear()
    return run


# ---------------------------------------------------------------------------
# Using a trained model
# ---------------------------------------------------------------------------

_cache: dict[str, Pipeline] = {}


def latest_run() -> Optional[ModelRun]:
    return db.session.scalar(select(ModelRun).order_by(ModelRun.id.desc()).limit(1))


def require_run() -> ModelRun:
    run = latest_run()
    if run is None:
        raise PredictionError("No model has been trained yet. Press “Train the model” first.")
    return run


def pipeline_for(run: ModelRun) -> Pipeline:
    if run.file_path not in _cache:
        if not Path(run.file_path).exists():
            raise PredictionError("The saved model file is missing; train the model again.")
        _cache[run.file_path] = joblib.load(run.file_path)["pipeline"]
    return _cache[run.file_path]


def describe(run: ModelRun) -> dict[str, Any]:
    """Everything about a run, JSON-ready (the reproducibility record)."""
    rows = json.loads(run.rows_json)
    return {
        "id": run.id, "created_at": run.created_at.isoformat(timespec="seconds") if run.created_at else None,
        "target": {"name": run.target, "label": TARGET_LABEL, "unit": TARGET_UNIT},
        "features": json.loads(run.features_json),
        "feature_info": {k: {"label": v[0], "unit": v[1]} for k, v in FEATURE_INFO.items()},
        "split": rows["split"], "rows": {k: rows[k] for k in ("train", "validation", "test")},
        "best_model": run.best_model, "best_label": MODEL_NAMES[run.best_model],
        "metrics": json.loads(run.metrics_json), "params": json.loads(run.params_json),
        "ranges": json.loads(run.ranges_json), "filters": json.loads(run.filters_json),
        "library_version": run.library_version, "file": Path(run.file_path).name,
        "method": {
            "selection": "lowest validation RMSE among the non-baseline models",
            "preprocessing": "missing numbers filled with the training median and scaled; categories one-hot encoded",
            "mape": f"mean absolute percentage error over unit-years emitting at least {MAPE_FLOOR:,} tons",
        },
    }


def test_predictions(run: ModelRun) -> pd.DataFrame:
    """The test year's units: actual, predicted and error (the held-out check)."""
    frame, _ = load_data(MultiDict(json.loads(run.filters_json)))
    part = frame[frame["reporting_year"] == run.test_year].copy()
    part["predicted"] = pipeline_for(run).predict(part[FEATURES])
    part["error"] = part["predicted"] - part[TARGET]
    return part


def _out_of_range(run_ranges: dict, row: dict) -> list[str]:
    problems = []
    for name in NUMERIC:
        r, v = run_ranges.get(name), row.get(name)
        if r is None or v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        label, unit = FEATURE_INFO[name]
        if v < r["min"] or v > r["max"]:
            problems.append(f"{label} {v:,.0f} {unit} is outside the training range "
                            f"({r['min']:,.0f} to {r['max']:,.0f}).")
    if row.get("operating_time") is not None and row["operating_time"] > HOURS_IN_LEAP_YEAR:
        problems.append(f"Hours running above {HOURS_IN_LEAP_YEAR:,} is impossible in one year.")
    for name in ("primary_fuel", "unit_type"):
        if row.get(name) is not None and row[name] not in run_ranges.get(name, []):
            problems.append(f"{FEATURE_INFO[name][0]} “{row[name]}” never appears in the training data.")
    return problems


def baseline_unit(run: ModelRun, unit_key: Optional[int] = None) -> dict[str, Any]:
    """A unit's latest record, or a typical test-year unit (median numbers,
    most common categories among units burning the most common fuel)."""
    frame, _ = load_data(MultiDict(json.loads(run.filters_json)))
    if unit_key:
        rows = frame[frame["unit_key"] == unit_key].sort_values("reporting_year")
        if rows.empty:
            raise PredictionError(f"Unit {unit_key} has no record with reported CO₂.")
        in_test = rows[rows["reporting_year"] == run.test_year]
        row = (in_test if len(in_test) else rows).iloc[-1]  # the held-out year when it has one
        base = {f: (None if pd.isna(row[f]) else (float(row[f]) if f in NUMERIC else str(row[f]))) for f in FEATURES}
        return {"name": f"{row['facility_name']} ({row['state_code']}) unit {row['epa_unit_id']}, "
                        f"{int(row['reporting_year'])}", "unit_key": int(unit_key),
                "features": base, "actual": float(row[TARGET]), "year": int(row["reporting_year"]),
                "steam_load": None if pd.isna(row["steam_load"]) else float(row["steam_load"])}
    test = frame[frame["reporting_year"] == run.test_year]
    fuel = test["primary_fuel"].mode().iloc[0]
    same = test[test["primary_fuel"] == fuel]
    base = {f: float(same[f].median()) for f in NUMERIC}
    base.update({f: str(same[f].mode().iloc[0]) for f in CATEGORICAL})
    return {"name": f"A typical {fuel.lower()} unit in {run.test_year} (median values)",
            "unit_key": None, "features": base, "actual": None, "year": None, "steam_load": None}


def _frame(rows: list[dict]) -> pd.DataFrame:
    """Rows of inputs as the model expects them (blank numbers become NaN)."""
    frame = pd.DataFrame(rows, columns=FEATURES)
    for name in NUMERIC:
        frame[name] = pd.to_numeric(frame[name], errors="coerce").astype("float64")
    return frame


def _predict_rows(run: ModelRun, rows: list[dict]) -> np.ndarray:
    return pipeline_for(run).predict(_frame(rows))


def sensitivity(run: ModelRun, variable: str, unit_key: Optional[int] = None,
                steps: int = 25) -> dict[str, Any]:
    """One variable at a time: hold the baseline unit fixed and step one
    feature from 20% below to 20% above its training range."""
    if variable not in NUMERIC:
        raise PredictionError(f"Choose one of: {', '.join(NUMERIC)}.")
    steps = max(5, min(int(steps), 60))
    ranges = json.loads(run.ranges_json)
    r = ranges[variable]
    base = baseline_unit(run, unit_key)
    span = r["max"] - r["min"]
    lo, hi = max(0.0, r["min"] - 0.2 * span), r["max"] + 0.2 * span
    if variable == "operating_time":
        hi = min(hi, float(HOURS_IN_LEAP_YEAR))
    xs = np.linspace(lo, hi, steps).tolist()
    rows = [{**base["features"], variable: x} for x in xs]
    ys = _predict_rows(run, rows).tolist()
    base_x = base["features"][variable]
    base_y = float(_predict_rows(run, [base["features"]])[0])
    label, unit = FEATURE_INFO[variable]
    return {
        "variable": variable, "label": label, "unit": unit, "baseline": {**base, "x": base_x, "prediction": base_y},
        "x": xs, "y": ys, "in_range": [r["min"] <= x <= r["max"] for x in xs],
        "training_range": r, "target": {"label": TARGET_LABEL, "unit": TARGET_UNIT},
        "held_constant": {f: base["features"][f] for f in FEATURES if f != variable},
        "warnings": _out_of_range(ranges, base["features"]),
    }


def parse_changes(args: MultiDict) -> dict[str, float]:
    """Custom scenario changes, in percent: ``gross_load=10&heat_input=-5``."""
    changes = {}
    for name in NUMERIC:
        raw = (args.get(name) or "").strip().rstrip("%")
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            raise PredictionError(f"The change for {FEATURE_INFO[name][0]} must be a percentage, e.g. 10 or -5.")
        if value <= -100:
            raise PredictionError(f"{FEATURE_INFO[name][0]} cannot fall by 100% or more.")
        changes[name] = value
    return changes


def scenarios(run: ModelRun, unit_key: Optional[int] = None,
              custom: Optional[dict[str, float]] = None) -> dict[str, Any]:
    """The preset scenarios (and a custom one) against the baseline, for one
    unit or for every test-year unit added together."""
    ranges = json.loads(run.ranges_json)
    if unit_key:
        base = baseline_unit(run, unit_key)
        rows = pd.DataFrame([base["features"]], columns=FEATURES)
        scope = base["name"]
        actual = base["actual"]
    else:
        part = test_predictions(run)
        rows = part[FEATURES].reset_index(drop=True)
        scope = f"All {len(rows):,} units in {run.test_year} (predictions added up)"
        actual = float(part[TARGET].sum())
    pipeline = pipeline_for(run)
    baseline = float(pipeline.predict(rows).sum())

    wanted = [(key, label, changes) for key, (label, changes) in SCENARIOS.items()]
    if custom:
        text = ", ".join(f"{FEATURE_INFO[k][0].split(' (')[0].lower()} {v:+g}%" for k, v in custom.items())
        wanted.append(("custom", f"Your scenario: {text}", custom))
    results = []
    for key, label, changes in wanted:
        changed = rows.copy()
        for name, percent in changes.items():
            changed[name] = changed[name] * (1 + percent / 100)
        value = float(pipeline.predict(changed).sum())
        warnings = []
        for name in changes:
            r = ranges[name]
            outside = int(((changed[name] < r["min"]) | (changed[name] > r["max"])).sum())
            if outside:
                warnings.append(f"{outside:,} of {len(changed):,} unit(s) have {FEATURE_INFO[name][0].lower()} "
                                f"outside the training range ({r['min']:,.0f}–{r['max']:,.0f} {FEATURE_INFO[name][1]}); "
                                "the model is guessing there.")
            if name == "operating_time":
                over = int((changed[name] > HOURS_IN_LEAP_YEAR).sum())
                if over:
                    warnings.append(f"{over:,} unit(s) would run more than {HOURS_IN_LEAP_YEAR:,} hours, "
                                    "which is impossible in one year.")
        results.append({
            "key": key, "label": label, "changes": changes, "prediction": value,
            "change": value - baseline,
            "pct_change": (value - baseline) / baseline * 100 if baseline else None,
            "warnings": warnings,
        })
    return {"scope": scope, "unit_key": unit_key, "baseline": baseline, "actual": actual,
            "target": {"label": TARGET_LABEL, "unit": TARGET_UNIT}, "scenarios": results,
            "formula": "% change = (scenario − baseline) / baseline × 100"}


# ---------------------------------------------------------------------------
# Predict one unit, and explain why the prediction is close or far off
# ---------------------------------------------------------------------------

_profiles: dict[int, dict[str, Any]] = {}
VERDICTS = [(10, "very close"), (25, "close"), (50, "off")]  # % error limits; beyond: "way off"
NEAR = (0.75, 1.33)  # "similar size" and "typical rate" mean within this ratio


def _profile(run: ModelRun) -> dict[str, Any]:
    """What the training years looked like: counts and typical CO2 per MWh."""
    if run.id not in _profiles:
        frame, _ = load_data(MultiDict(json.loads(run.filters_json)))
        train = frame[frame["reporting_year"].isin([int(y) for y in run.train_years.split(",")])]
        made = train[train["gross_load"] > 0]
        rate = made[TARGET] / made["gross_load"]
        by_pair = rate.groupby([made["primary_fuel"], made["unit_type"]])
        _profiles[run.id] = {
            "fuel_counts": train["primary_fuel"].value_counts().to_dict(),
            "type_counts": train["unit_type"].value_counts().to_dict(),
            "rate_fuel": rate.groupby(made["primary_fuel"]).median().to_dict(),
            "rate_pair": {k: v for k, v in by_pair.median().items() if by_pair.size()[k] >= 30},
            "load": made["gross_load"].to_numpy(), "fuel": made["primary_fuel"].to_numpy(),
            "median_load": float(train["gross_load"].median()),
        }
    return _profiles[run.id]


def _verdict(pct: Optional[float]) -> Optional[str]:
    if pct is None:
        return None
    for limit, word in VERDICTS:
        if abs(pct) <= limit:
            return word
    return "way off"


def _tree_range(run: ModelRun, row: dict) -> Optional[dict[str, float]]:
    """For a random forest: what its trees disagree about (10th to 90th percentile)."""
    pipeline = pipeline_for(run)
    model = pipeline.named_steps["model"]
    if not hasattr(model, "estimators_"):
        return None
    x = pipeline.named_steps["prepare"].transform(_frame([row]))
    votes = np.array([tree.predict(x)[0] for tree in model.estimators_])
    return {"low": float(np.percentile(votes, 10)), "high": float(np.percentile(votes, 90)), "trees": len(votes)}


def explain(run: ModelRun, row: dict, prediction: float, actual: Optional[float],
            steam_load: Optional[float] = None) -> list[dict[str, str]]:
    """Plain-English reasons, each marked good (helps the prediction) or bad
    (makes it harder), from comparing the unit with the training years."""
    prof, reasons = _profile(run), []
    load, fuel, kind = row.get("gross_load"), row.get("primary_fuel"), row.get("unit_type")
    missing_load = load is None or (isinstance(load, float) and math.isnan(load))
    if missing_load:
        steam = f" It reported {steam_load:,.0f} thousand lb of steam instead." if steam_load else ""
        reasons.append({"kind": "bad", "text": (
            "It reported no electricity generated, which is usual for industrial boilers that make steam or heat "
            f"rather than power.{steam} The model filled in a typical value ({prof['median_load']:,.0f} MWh), "
            "so it is guessing this unit's size. This is the main cause of the largest misses.")})
    elif load == 0 and actual:
        reasons.append({"kind": "bad", "text": (
            "It reported 0 MWh of electricity but still emitted CO₂, so it probably makes steam or heat. "
            "The model only knows about electricity, so it expects almost no CO₂.")})
    for problem in _out_of_range(json.loads(run.ranges_json), row):
        reasons.append({"kind": "bad", "text": problem + " The model has never seen a unit like this, so it is guessing."})
    for name, counts in (("primary_fuel", prof["fuel_counts"]), ("unit_type", prof["type_counts"])):
        n = int(counts.get(row.get(name), 0))
        if 0 < n < 50:
            reasons.append({"kind": "bad", "text": (
                f"The model saw only {n} training records with {FEATURE_INFO[name][0].lower()} “{row[name]}”, "
                "too few to learn that group well.")})
    if not missing_load and load and load > 0:
        typical = prof["rate_pair"].get((fuel, kind), prof["rate_fuel"].get(fuel))
        group = f"{fuel.lower()} {kind.lower()}" if (fuel, kind) in prof["rate_pair"] else f"{fuel.lower()}"
        implied = prediction / load
        far = bool(typical) and (implied > typical * 1.5 or implied < typical / 1.5)
        explained_far = False
        near = (prof["load"] >= load * NEAR[0]) & (prof["load"] <= load * NEAR[1])
        if near.sum() >= 20:
            fuels = pd.Series(prof["fuel"][near]).value_counts()
            share = float(fuels.get(fuel, 0) / near.sum())
            top = fuels.index[0]
            size = f"{int(near.sum()):,} training units of a similar size ({load * NEAR[0]:,.0f}–{load * NEAR[1]:,.0f} MWh)"
            if share < 0.3 and top != fuel and far:
                explained_far = True
                reasons.append({"kind": "bad", "text": (
                    f"Among the {size}, only {share:.0%} burn {fuel.lower()}; most burn {top.lower()}. The model's answer is "
                    f"pulled toward them: it works out to {implied:.2f} tons of CO₂ per MWh instead of the typical "
                    f"{typical:.2f} for {group} units.")})
            elif share < 0.3 and top != fuel:
                reasons.append({"kind": "info", "text": (
                    f"Only {share:.0%} of the {size} burn {fuel.lower()} (most burn {top.lower()}), but its fuel, type "
                    "and equipment still told the model what kind of unit it is.")})
            else:
                reasons.append({"kind": "good", "text": (
                    f"The training data has {int(near.sum()):,} units of a similar size, {share:.0%} of them burning "
                    f"{fuel.lower()}, so the model has plenty of examples like this one.")})
        if typical and actual is not None:
            rate = actual / load
            if rate < typical * NEAR[0] or rate > typical * NEAR[1]:
                word = "cleaner (more efficient)" if rate < typical else "dirtier (less efficient)"
                reasons.append({"kind": "bad", "text": (
                    f"It really emitted {rate:.2f} tons of CO₂ per MWh, while a typical {group} unit emits {typical:.2f}: "
                    f"it is {word} than usual. The inputs do not describe efficiency, so the model expects the typical rate.")})
            else:
                reasons.append({"kind": "good", "text": (
                    f"It really emitted {rate:.2f} tons of CO₂ per MWh, close to the typical {typical:.2f} for a {group} unit: "
                    "exactly the pattern the model learned.")})
        if far and not explained_far:
            reasons.append({"kind": "bad", "text": (
                f"The prediction works out to {implied:.2f} tons per MWh, far from the typical {typical:.2f} for {group} "
                "units: the model is treating it like a different kind of unit.")})
    if actual is not None and 0 < actual < MAPE_FLOOR:
        reasons.append({"kind": "info", "text": (
            f"It is a small emitter ({actual:,.0f} tons), so even a small miss in tons is a large percentage.")})
    if not any(r["kind"] == "bad" for r in reasons):
        reasons.append({"kind": "good", "text": "Every input is inside what the model learned from, so this is the kind of unit it predicts best."})
    return reasons


def _inputs(run: ModelRun, base: dict, args: MultiDict) -> dict[str, Any]:
    """The unit's inputs with any values typed on the page."""
    row = dict(base)
    for name in NUMERIC:
        raw = args.get(name)
        if raw is None:
            continue
        raw = str(raw).strip().replace(",", "")
        if raw == "":
            row[name] = None
            continue
        try:
            value = float(raw)
        except ValueError:
            raise PredictionError(f"{FEATURE_INFO[name][0]} must be a number.")
        if value < 0:
            raise PredictionError(f"{FEATURE_INFO[name][0]} cannot be negative.")
        row[name] = value
    for name in CATEGORICAL:
        raw = args.get(name)
        if raw is not None and str(raw).strip():
            value = str(raw).strip()
            if name.startswith("has_") and value not in ("yes", "no"):
                raise PredictionError(f"{FEATURE_INFO[name][0]} must be yes or no.")
            row[name] = value
    return row


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-6)
    return (a is None and b is None) or a == b


def predict_one(run: ModelRun, unit_key: Optional[int] = None,
                args: Optional[MultiDict] = None) -> dict[str, Any]:
    """Predict one unit (a real one, optionally with edited inputs, or a
    typical unit), compare it with the real value and say why it is close or off."""
    base = baseline_unit(run, unit_key)
    row = _inputs(run, base["features"], args or MultiDict())
    edited = [f for f in FEATURES if not _same(row[f], base["features"][f])]
    prediction = max(0.0, float(_predict_rows(run, [row])[0]))
    actual = base["actual"] if not edited else None
    error = prediction - actual if actual is not None else None
    pct = error / actual * 100 if actual else None
    return {
        "name": base["name"], "unit_key": base["unit_key"], "year": base["year"],
        "inputs": row, "real_inputs": base["features"], "edited": edited,
        "prediction": prediction, "actual": actual, "real_value": base["actual"],
        "error": error, "pct_error": pct, "verdict": _verdict(pct),
        "range": _tree_range(run, row),
        "reasons": explain(run, row, prediction, actual, base["steam_load"] if not edited else None),
        "warnings": _out_of_range(json.loads(run.ranges_json), row),
        "choices": {f: json.loads(run.ranges_json)[f] for f in CATEGORICAL},
    }


def _label(r) -> str:
    return f"{r.facility_name} ({r.state_code}) unit {r.epa_unit_id}"


def find_units(run: ModelRun, query: str = "", limit: int = 15) -> list[dict[str, Any]]:
    """Test-year units whose facility, state or unit ID matches ``query``."""
    part = test_predictions(run)
    if query.strip():
        text = (part["facility_name"].astype(str) + " " + part["state_code"].astype(str) + " "
                + part["epa_unit_id"].astype(str)).str.lower()
        part = part[text.str.contains(query.strip().lower(), regex=False)]
    part = part.sort_values(TARGET, ascending=False).head(max(1, min(limit, 50)))
    return [_unit_row(r) for r in part.itertuples()]


def _unit_row(r) -> dict[str, Any]:
    pct = (r.predicted - r.co2_mass) / r.co2_mass * 100 if r.co2_mass else None
    return {"unit_key": int(r.unit_key), "name": _label(r), "fuel": r.primary_fuel,
            "actual": float(r.co2_mass), "predicted": float(r.predicted), "pct_error": pct, "verdict": _verdict(pct)}


def highlights(run: ModelRun, n: int = 8, floor: float = 10_000) -> dict[str, Any]:
    """The test year's closest predictions and biggest misses (units emitting
    at least ``floor`` tons), each with its main reason."""
    part = test_predictions(run)
    part = part[part[TARGET] >= floor].copy()
    part["abs_pct"] = (part["error"] / part[TARGET]).abs() * 100
    out = {}
    for key, rows in (("closest", part.nsmallest(n, "abs_pct")), ("misses", part.nlargest(n, "abs_pct"))):
        items = []
        for r in rows.itertuples():
            row = {f: (None if pd.isna(getattr(r, f)) else getattr(r, f)) for f in FEATURES}
            reasons = explain(run, row, float(r.predicted), float(r.co2_mass),
                              None if pd.isna(r.steam_load) else float(r.steam_load))
            main = next((x for x in reasons if x["kind"] == ("bad" if key == "misses" else "good")), reasons[0])
            items.append({**_unit_row(r), "reason": main["text"]})
        out[key] = items
    missing = part["gross_load"].isna()
    out["summary"] = {
        "floor": floor, "units": int(len(part)),
        "no_electricity": int(missing.sum()),
        "share_of_big_misses_without_electricity": float(missing[part["abs_pct"] > 50].mean()) if (part["abs_pct"] > 50).any() else None,
        "within_10": float((part["abs_pct"] <= 10).mean()), "within_25": float((part["abs_pct"] <= 25).mean()),
    }
    return out
