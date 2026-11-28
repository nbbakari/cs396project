"""Prediction page (Phase 2, weeks 4 to 6): train and compare models, then
explore sensitivity and scenarios; downloads carry their metadata."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.services import prediction as pr
from app.services.exports import requested_format, tabular_response, workbook_response

prediction_bp = Blueprint("prediction", __name__, url_prefix="/prediction")


def _units_to_pick(run, limit: int = 40) -> list[tuple[int, str]]:
    """The test year's largest emitters, for the "baseline unit" menus."""
    part = pr.test_predictions(run).sort_values(pr.TARGET, ascending=False).head(limit)
    return [(int(r.unit_key), f"{r.facility_name} ({r.state_code}) unit {r.epa_unit_id}")
            for r in part.itertuples()]


@prediction_bp.route("")
def page():
    run = pr.latest_run()
    if run is None:
        return render_template("prediction.html", run=None)
    try:
        info = pr.describe(run)
        units = _units_to_pick(run)
    except pr.PredictionError as exc:
        flash(str(exc), "warning")
        return render_template("prediction.html", run=None)
    return render_template("prediction.html", run=run, info=info, units=units,
                           scenarios=pr.SCENARIOS, numeric=pr.NUMERIC, categorical=pr.CATEGORICAL,
                           feature_info=pr.FEATURE_INFO, years=_year_choices(info))


def _year_choices(info) -> list[dict]:
    """Every year with reported CO2, its record count and its current role."""
    split = info["split"]
    role = {split["validation_year"]: "validation", split["test_year"]: "test",
            **{y: "train" for y in split["train_years"]}}
    return [{"year": int(y), "records": n, "role": role.get(int(y), "set aside")}
            for y, n in sorted(split["records"].items())]


@prediction_bp.route("/train", methods=["POST"])
def train():
    try:
        run = pr.train(years=pr.parse_years(request.form))
    except (pr.PredictionError, SQLAlchemyError) as exc:
        db.session.rollback()
        flash(f"Could not train the model: {exc}", "danger")
        return redirect(url_for("prediction.page"))
    metrics = json.loads(run.metrics_json)[run.best_model]["test"]
    flash(f"Trained 4 models on {run.train_years.replace(',', ', ')} (validated on {run.validation_year}). "
          f"Best: {pr.MODEL_NAMES[run.best_model]} (R² {metrics['r2']:.3f} on {run.test_year}).", "success")
    return redirect(url_for("prediction.page"))


def _about(run, extra: list[tuple[str, object]] = ()) -> list[list[object]]:
    """The metadata sheet: when, which data, which model, how it was tested."""
    info = pr.describe(run)
    rows = [
        ["application", "epaData"],
        ["generated_at", datetime.now(timezone.utc).isoformat(timespec="seconds")],
        ["model_run", run.id],
        ["trained_at", info["created_at"]],
        ["target", f"{info['target']['name']}: {info['target']['label']} ({info['target']['unit']})"],
        ["model", f"{run.best_model}: {info['best_label']}"],
        ["model_parameters", json.dumps(info["params"][run.best_model])],
        ["features", ", ".join(info["features"]["numeric"] + info["features"]["categorical"])],
        ["train_years", ", ".join(map(str, info["split"]["train_years"]))],
        ["validation_year", info["split"]["validation_year"]],
        ["test_year", info["split"]["test_year"]],
        ["set_aside_years", ", ".join(map(str, info["split"]["set_aside_years"])) or "none"],
        ["data_filters", json.dumps(info["filters"]) if info["filters"] else "all records"],
        ["selection_rule", info["method"]["selection"]],
        ["preprocessing", info["method"]["preprocessing"]],
        ["library", info["library_version"]],
        ["model_file", info["file"]],
        *[[k, v] for k, v in extra],
        [],
        ["excluded feature", "why"],
        *[[k, v] for k, v in info["features"]["excluded"].items()],
        [],
        ["model", "part", "n", "MAE", "RMSE", "R2", "MAPE %"],
    ]
    for name, m in info["metrics"].items():
        for part in ("train", "validation", "test"):
            x = m[part]
            rows.append([name, part, x["n"], x["mae"], x["rmse"], x["r2"], x["mape"]])
    return rows


@prediction_bp.route("/download")
def download():
    """The test year's predictions next to the actual values."""
    run = pr.latest_run()
    if run is None:
        flash("Train the model first.", "warning")
        return redirect(url_for("prediction.page"))
    part = pr.test_predictions(run)
    columns = ["facility_id", "facility_name", "state_code", "epa_unit_id", "unit_key", "reporting_year",
               *pr.FEATURES, pr.TARGET, "predicted", "error"]
    rows = list(part[columns].astype(object).where(part[columns].notna(), None).itertuples(index=False, name=None))
    stem = f"co2-predictions-{run.test_year}"
    if requested_format(request.args.get("format")) == "csv":
        return tabular_response(columns, rows, stem, "csv")
    return workbook_response([("predictions", columns, rows), ("about", None, _about(run))], stem)


@prediction_bp.route("/scenarios/download")
def scenarios_download():
    """The scenario comparison shown on the page, with its metadata."""
    run = pr.latest_run()
    if run is None:
        flash("Train the model first.", "warning")
        return redirect(url_for("prediction.page"))
    try:
        unit = request.args.get("unit", type=int)
        result = pr.scenarios(run, unit, pr.parse_changes(request.args))
    except pr.PredictionError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("prediction.page"))
    columns = ["scenario", "changes_percent", "predicted_co2_tons", "change_tons", "pct_change", "warnings"]
    rows = [["Baseline (no change)", "", result["baseline"], 0, 0, ""]]
    rows += [[s["label"], json.dumps(s["changes"]), s["prediction"], s["change"], s["pct_change"],
              " ".join(s["warnings"])] for s in result["scenarios"]]
    stem = "co2-scenarios"
    if requested_format(request.args.get("format")) == "csv":
        return tabular_response(columns, rows, stem, "csv")
    about = _about(run, [("scenario_scope", result["scope"]), ("formula", result["formula"]),
                         ("actual_total_tons", result["actual"])])
    return workbook_response([("scenarios", columns, rows), ("about", None, about)], stem)


@prediction_bp.route("/model.json")
def model_json():
    """The full reproducibility record of the current model."""
    run = pr.latest_run()
    if run is None:
        return Response(json.dumps({"error": "No model trained"}), status=404, mimetype="application/json")
    body = json.dumps(pr.describe(run), indent=2)
    return Response(body, mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="co2-model-{run.id}.json"'})
