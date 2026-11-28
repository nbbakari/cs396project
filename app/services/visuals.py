"""Data for the Plotly visualization dashboard (Phase 2, week 3).

Every chart reads the same analytical data layer as the Week 2 pages
(:func:`app.services.statistics.load_selection`), so a chart can never
disagree with the statistics, comparison or TRACI pages:

- records are chosen with the shared explorer filters (``state``,
  ``year_min``, ``year_max``, ``year`` ...), plus ``fuel`` for one exact
  primary fuel;
- values CAMPD left blank are missing, never 0;
- a group's rate is total numerator / total denominator (see
  :func:`statistics.group_value`);
- TRACI impacts come from the stored EPA TRACI factors (kg equivalents).
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
import pandas as pd
from werkzeug.datastructures import MultiDict

from app.glossary import meaning
from app.services.analysis import Variable, dataset_counts, parse_analysis
from app.services.impacts import DISCLAIMER, ImpactCategory, impact_summary
from app.services.statistics import (
    DIMENSIONS,
    aggregation,
    compare_groups,
    group_value,
    load_selection,
    shown_groups,
)
from app.services.statistics import all_variables as _all_variables

# The metrics offered in the dashboard's menus, in order.
METRICS = (
    "co2_mass", "so2_mass", "nox_mass", "gross_load", "heat_input", "operating_time",
    "co2_intensity", "so2_intensity", "nox_intensity", "heat_rate",
)
CORRELATION_METRICS = ("operating_time", "gross_load", "heat_input", "co2_mass", "so2_mass", "nox_mass")
GROUPS = {"state": "state_code", "fuel": "primary_fuel"}
# Few enough lines to read at a glance; the rest are in the Rankings tab.
MAX_SERIES = 5

# Names for readers who are not scientists: (full label, short label, unit).
FRIENDLY = {
    "co2_mass": ("Carbon dioxide (CO₂) emitted", "CO₂ emitted", "tons"),
    "so2_mass": ("Sulfur dioxide (SO₂) emitted", "SO₂ emitted", "tons"),
    "nox_mass": ("Nitrogen oxides (NOx) emitted", "NOx emitted", "tons"),
    "gross_load": ("Electricity generated", "Electricity generated", "MWh"),
    "heat_input": ("Fuel energy burned (heat input)", "Fuel energy burned", "MMBtu"),
    "operating_time": ("Hours running (operating time)", "Hours running", "hours"),
    "co2_intensity": ("CO₂ per MWh of electricity", "CO₂ per MWh", "tons per MWh"),
    "so2_intensity": ("SO₂ per MWh of electricity", "SO₂ per MWh", "tons per MWh"),
    "nox_intensity": ("NOx per MWh of electricity", "NOx per MWh", "tons per MWh"),
    "heat_rate": ("Fuel burned per MWh (heat rate; lower is more efficient)", "Heat rate", "MMBtu per MWh"),
}
KIND = {"sum": "total", "ratio": "rate", "mean": "average"}


class VizError(ValueError):
    """Bad chart parameters; the message is safe to show."""


def selection(args: MultiDict) -> tuple[pd.DataFrame, list[ImpactCategory], dict[str, Variable]]:
    """The unit-years the dashboard's filters select, with indicators and impacts."""
    analysis = parse_analysis(args)
    if analysis.errors:
        raise VizError(" ".join(analysis.errors))
    units, cats = load_selection(analysis)
    fuel = (args.get("fuel") or "").strip()
    if fuel:
        units = units[units["primary_fuel"] == fuel]
    return units, cats, _all_variables("unit", cats)


def metric_info(var: Variable) -> dict[str, str]:
    """Plain names for a metric, its unit, and whether it is a total, a rate
    (per MWh) or an average, which decides how charts describe it."""
    if var.name in FRIENDLY:
        label, short, unit = FRIENDLY[var.name]
    else:
        plain = meaning(var.name)
        label = f"{var.label} ({plain})" if plain else var.label
        short, unit = var.label, var.unit
    return {"metric": var.name, "label": label, "short": short, "unit": unit,
            "kind": KIND[aggregation(var)]}


def metric_menu(cats: list[ImpactCategory]) -> list[dict[str, str]]:
    variables = _all_variables("unit", cats)
    return [metric_info(variables[name]) for name in METRICS if name in variables]


def _pick(variables: dict[str, Variable], name: Optional[str], default: str) -> Variable:
    name = (name or "").strip() or default
    if name not in variables:
        raise VizError(f"'{name}' is not a variable that can be charted.")
    return variables[name]


def _clean(value: Any) -> Optional[float]:
    if value is None:
        return None
    value = float(value)
    return None if np.isnan(value) or np.isinf(value) else value


def _labels(units: pd.DataFrame, column: str) -> pd.Series:
    keys = units[column]
    blank = keys.isna() | (keys.astype(str).str.strip() == "")
    return keys.astype(object).where(~blank, "(not reported)")


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------


def timeseries(args: MultiDict) -> dict[str, Any]:
    """A metric by year, optionally one line per state or fuel (the 8 largest)."""
    units, cats, variables = selection(args)
    var = _pick(variables, args.get("metric"), "co2_mass")
    group = (args.get("group") or "none").strip()
    if group not in ("none", *GROUPS):
        raise VizError("group must be none, state or fuel.")

    def series(name: str, frame: pd.DataFrame) -> dict[str, Any]:
        years = sorted(int(y) for y in frame["reporting_year"].unique())
        parts = {y: frame[frame["reporting_year"] == y] for y in years}
        return {"name": name, "x": years,
                "y": [_clean(group_value(parts[y], var)) for y in years],
                "records": [int(len(parts[y])) for y in years]}

    if group == "none":
        lines = [series("All selected units", units)] if len(units) else []
    else:
        column = GROUPS[group]
        dim = "state" if group == "state" else "primary_fuel"
        ranked = shown_groups(compare_groups(units, var, dim)["groups"], "desc", MAX_SERIES)
        keys = _labels(units, column)
        lines = [series(str(g["label"]), units[keys == g["group"]]) for g in ranked]
    return {**metric_info(var), "group": group, "series": lines,
            "records_by_year": {str(k): int(v) for k, v in units["reporting_year"].value_counts().sort_index().items()}}


def bar(args: MultiDict) -> dict[str, Any]:
    """The top N states, fuels or facilities, ranked as on the Compare page."""
    units, cats, variables = selection(args)
    var = _pick(variables, args.get("metric"), "co2_mass")
    by = (args.get("by") or "state").strip()
    dim = {"state": "state", "fuel": "primary_fuel", "facility": "facility"}.get(by)
    if dim is None:
        raise VizError("by must be state, fuel or facility.")
    try:
        limit = max(1, min(int(args.get("limit") or 10), 25))
    except ValueError:
        raise VizError("limit must be a whole number.")
    result = compare_groups(units, var, dim)
    top = shown_groups(result["groups"], "desc", limit)
    return {**metric_info(var), "by": by, "noun": DIMENSIONS[dim][2],
            "labels": [str(g["label"]) for g in top], "values": [_clean(g["value"]) for g in top],
            "records": [g["values_present"] for g in top],
            "aggregation": result["aggregation_text"], "group_count": result["group_count"],
            "total": _clean(result["total"]),
            "reference": {"label": result["reference"]["label"],
                          "value": _clean(result["reference"]["value"])}}


def distribution(args: MultiDict) -> dict[str, Any]:
    """Every reported unit-year value (missing left out), overall and for the
    6 most common fuels."""
    units, cats, variables = selection(args)
    var = _pick(variables, args.get("metric"), "co2_mass")
    values = units[var.name]
    present = values.notna()
    fuels = _labels(units, "primary_fuel")[present]
    reported = values[present]
    top = fuels.value_counts().index[:6]
    return {**metric_info(var),
            "count": int(present.sum()), "missing": int((~present).sum()),
            "zeros": int((reported == 0).sum()),
            "values": [float(v) for v in reported],
            "groups": {str(f): [float(v) for v in reported[fuels == f]] for f in top}}


def scatter(args: MultiDict) -> dict[str, Any]:
    """One point per unit-year that reported both metrics, with Pearson's r."""
    units, cats, variables = selection(args)
    xv = _pick(variables, args.get("x"), "heat_input")
    yv = _pick(variables, args.get("y"), "co2_mass")
    both = units[xv.name].notna() & units[yv.name].notna()
    part = units[both]
    r = None
    if len(part) >= 3 and part[xv.name].std() > 0 and part[yv.name].std() > 0:
        r = _clean(np.corrcoef(part[xv.name], part[yv.name])[0, 1])
    names = (part["facility_name"].astype(str) + " unit " + part["epa_unit_id"].astype(str)
             + " (" + part["reporting_year"].astype(str) + ")")
    return {"x_meta": metric_info(xv), "y_meta": metric_info(yv), "r": r,
            "count": int(len(part)), "left_out": int((~both).sum()),
            "points": {"name": names.tolist(), "fuel": _labels(part, "primary_fuel").astype(str).tolist(),
                       "x": part[xv.name].astype(float).tolist(), "y": part[yv.name].astype(float).tolist()}}


def correlation(args: MultiDict) -> dict[str, Any]:
    """Pearson correlations between the measurements, over unit-years that
    reported all of them."""
    units, cats, variables = selection(args)
    complete = units[list(CORRELATION_METRICS)].dropna()
    matrix = complete.corr() if len(complete) >= 3 else None
    return {"labels": [metric_info(variables[m])["short"] for m in CORRELATION_METRICS],
            "matrix": None if matrix is None else
            [[_clean(matrix.loc[a, b]) for b in CORRELATION_METRICS] for a in CORRELATION_METRICS],
            "count": int(len(complete)), "left_out": int(len(units) - len(complete))}


def facility_map(args: MultiDict) -> dict[str, Any]:
    """Each facility's value of a metric, at its location."""
    units, cats, variables = selection(args)
    var = _pick(variables, args.get("metric"), "co2_mass")
    places = units.drop_duplicates("facility_id").set_index("facility_id")[["latitude", "longitude"]]
    groups = compare_groups(units, var, "facility")["groups"] if len(units) else []
    points = {"name": [], "lat": [], "lon": [], "value": [], "rank": []}
    no_location = 0
    for g in groups:
        if g["value"] is None:
            continue
        lat, lon = places.loc[g["group"], "latitude"], places.loc[g["group"], "longitude"]
        if pd.isna(lat) or pd.isna(lon):
            no_location += 1
            continue
        points["name"].append(str(g["label"]))
        points["lat"].append(float(lat))
        points["lon"].append(float(lon))
        points["value"].append(float(g["value"]))
        points["rank"].append(g["rank"])
    return {**metric_info(var), "points": points, "facilities": len(points["name"]),
            "no_location": no_location}


def traci_by_year(args: MultiDict) -> dict[str, Any]:
    """Each TRACI category's potential impact per year, from the stored factors."""
    units, cats, variables = selection(args)
    years = sorted(int(y) for y in units["reporting_year"].unique())
    by_year = {y: impact_summary(units[units["reporting_year"] == y], cats) for y in years}
    categories = []
    for i, cat in enumerate(cats):
        categories.append({
            "key": cat.slug, "label": cat.label, "unit": cat.unit, "formula": cat.formula,
            "values": [_clean(by_year[y][i]["total"]) for y in years],
            "per_mwh": [_clean(by_year[y][i]["intensity"]) for y in years],
            "left_out": [by_year[y][i]["records_missing"] for y in years],
        })
    return {"years": years, "records": [int((units["reporting_year"] == y).sum()) for y in years],
            "version": cats[0].version if cats else None, "categories": categories,
            "note": DISCLAIMER, "selection": dataset_counts(units)}


def summary(args: MultiDict) -> dict[str, Any]:
    """The headline numbers for the selection, for the cards above the charts."""
    units, cats, variables = selection(args)
    counts = dataset_counts(units)
    return {
        **counts,
        "co2_mass": _clean(group_value(units, variables["co2_mass"])),
        "gross_load": _clean(group_value(units, variables["gross_load"])),
        "co2_intensity": _clean(group_value(units, variables["co2_intensity"])),
        "so2_mass": _clean(group_value(units, variables["so2_mass"])),
        "nox_mass": _clean(group_value(units, variables["nox_mass"])),
    }
