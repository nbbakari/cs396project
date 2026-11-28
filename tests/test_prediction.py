"""Weeks 4-6: the prediction model, sensitivity, scenarios, exports and the
page, end to end on a small synthetic dataset where CO2 depends on
electricity generated and fuel, so the right answers are known."""

import io
import json
import math
from pathlib import Path

import numpy as np
import openpyxl
import pytest
from sqlalchemy import create_engine, inspect
from werkzeug.datastructures import MultiDict

from app.services import prediction as pr
from tests.conftest import sample_csv
from tests.test_analysis import _import
from tests.test_traci import upgrade_to

RATE = {"Coal": 1.0, "Pipeline Natural Gas": 0.4}


def make_rows():
    rows = []
    rng = np.random.default_rng(1)
    for year in (2018, 2019, 2020, 2021):
        for u in range(30):
            fuel = "Coal" if u % 2 else "Pipeline Natural Gas"
            load = 1000 + 400 * u + 50 * (year - 2018)
            co2 = RATE[fuel] * load * (1 + rng.normal(0, 0.02))
            hours = 3000 + 100 * u
            rows.append(f"Plant {u},{100 + u},1,{year},KY,,{load},{load * 10},{co2:.1f},5,3,{hours},{fuel},"
                        f"{'Stoker' if fuel == 'Coal' else 'Combined cycle'},"
                        f"{'Wet Limestone' if fuel == 'Coal' else ''}")
    # A year with little data: set aside, never used.
    rows.append("Plant 0,100,1,2017,KY,,1000,10000,400,5,3,3000,Pipeline Natural Gas,Combined cycle,")
    # CO2 not reported: not a training example (never a 0).
    rows.append("Plant 99,199,1,2019,KY,,5000,50000,,5,3,4000,Coal,Stoker,")
    # Gross load not reported: kept, filled with the training median.
    rows.append("Plant 98,198,1,2021,KY,,,30000,3000,5,3,4000,Coal,Stoker,Wet Limestone")
    return rows


@pytest.fixture
def data(app):
    from app.services.ingest import ingest
    from app.services.validation import read_table, validate

    result = validate(read_table(io.BytesIO(sample_csv(make_rows())), "csv"))
    return ingest(result, dataset_name="model", data_source="CSV upload", source_type="upload",
                  original_filename="model.csv")


@pytest.fixture
def run(data):
    return pr.train()


# --- Week 4: target, features, split, models, metrics -----------------------


def test_no_feature_leaks_the_target():
    leaky = {"co2_mass", "co2_intensity", "heat_input", "heat_rate", "so2_mass", "nox_mass",
             "reporting_year", "facility_id", "unit_key"}
    assert not leaky & set(pr.FEATURES)
    assert not any(f.startswith("traci_") for f in pr.FEATURES)
    assert "heat_input" in pr.EXCLUDED


def test_split_is_chronological(data):
    frame, _ = pr.load_data()
    split = pr.chronological_split(frame)
    assert split["train_years"] == [2018, 2019]
    assert (split["validation_year"], split["test_year"]) == (2020, 2021)
    assert split["set_aside_years"] == [2017]
    assert max(split["train_years"]) < split["validation_year"] < split["test_year"]


def test_unreported_target_is_dropped_and_missing_inputs_are_kept(data):
    frame, _ = pr.load_data()
    assert 199 not in set(frame["facility_id"])  # blank CO2: not an example
    row = frame[frame["facility_id"] == 198]
    assert len(row) == 1 and math.isnan(row.iloc[0]["gross_load"])


def test_too_few_years_is_refused(app):
    _import(["Plant A,100,1,2022,KY,,1000,10000,400,1,1,100,Coal,Stoker,"])
    with pytest.raises(pr.PredictionError, match="three years"):
        pr.train()


def test_training_compares_baseline_and_three_models(run):
    info = pr.describe(run)
    assert set(info["metrics"]) == {"baseline", "ridge", "tree", "forest"}
    assert info["best_model"] != "baseline"
    best, base = info["metrics"][info["best_model"]]["test"], info["metrics"]["baseline"]["test"]
    assert best["r2"] > 0.9 and best["mae"] < base["mae"] / 3
    assert info["rows"] == {"train": 60, "validation": 30, "test": 31}
    # The chosen model has the lowest validation RMSE of the three.
    rmse = {k: v["validation"]["rmse"] for k, v in info["metrics"].items() if k != "baseline"}
    assert info["best_model"] == min(rmse, key=rmse.get)


def test_baseline_predicts_the_training_mean(run):
    frame, _ = pr.load_data()
    train = frame[frame["reporting_year"].isin([2018, 2019])]["co2_mass"]
    test = frame[frame["reporting_year"] == 2021]["co2_mass"]
    expected = float(np.mean(np.abs(test - train.mean())))
    assert pr.describe(run)["metrics"]["baseline"]["test"]["mae"] == pytest.approx(expected)


def test_metrics_match_a_hand_calculation(run):
    part = pr.test_predictions(run)
    errors = part["predicted"] - part["co2_mass"]
    m = pr.describe(run)["metrics"][run.best_model]["test"]
    assert m["mae"] == pytest.approx(errors.abs().mean())
    assert m["rmse"] == pytest.approx(math.sqrt((errors ** 2).mean()))
    ss_res, ss_tot = (errors ** 2).sum(), ((part["co2_mass"] - part["co2_mass"].mean()) ** 2).sum()
    assert m["r2"] == pytest.approx(1 - ss_res / ss_tot)
    big = part["co2_mass"] >= pr.MAPE_FLOOR
    assert m["mape"] == pytest.approx((errors[big].abs() / part["co2_mass"][big]).mean() * 100)


def test_saved_model_reloads_with_the_same_predictions(run):
    before = pr.test_predictions(run)["predicted"].to_numpy()
    pr._cache.clear()
    assert Path(run.file_path).exists()
    assert np.allclose(pr.test_predictions(run)["predicted"].to_numpy(), before)


def test_training_ranges_and_record(run):
    info = pr.describe(run)
    assert info["ranges"]["gross_load"]["min"] == 1000
    assert info["ranges"]["gross_load"]["max"] == 1000 + 400 * 29 + 50
    assert "Coal" in info["ranges"]["primary_fuel"]
    assert info["library_version"].startswith("scikit-learn")


# --- Week 5: sensitivity and scenarios ----------------------------------------


def test_sensitivity_steps_one_variable(run):
    d = pr.sensitivity(run, "gross_load", steps=20)
    assert len(d["x"]) == len(d["y"]) == 20
    r = d["training_range"]
    assert d["x"][0] < r["min"] and d["x"][-1] > r["max"]  # the curve runs past the data
    assert d["in_range"][0] is False and d["in_range"][-1] is False and any(d["in_range"])
    assert "gross_load" not in d["held_constant"] and "primary_fuel" in d["held_constant"]
    inside = [y for y, ok in zip(d["y"], d["in_range"]) if ok]
    assert inside[-1] > inside[0]  # more electricity, more CO2
    with pytest.raises(pr.PredictionError):
        pr.sensitivity(run, "co2_mass")


def test_sensitivity_for_a_chosen_unit(run):
    frame, _ = pr.load_data()
    key = int(frame[frame["facility_id"] == 129]["unit_key"].iloc[0])
    d = pr.sensitivity(run, "operating_time", unit_key=key)
    assert "Plant 29" in d["baseline"]["name"] and d["baseline"]["actual"] > 0
    assert max(d["x"]) <= pr.HOURS_IN_LEAP_YEAR


def test_scenarios_report_change_and_percent(run):
    d = pr.scenarios(run)
    assert {s["key"] for s in d["scenarios"]} == set(pr.SCENARIOS)
    for s in d["scenarios"]:
        assert s["change"] == pytest.approx(s["prediction"] - d["baseline"])
        assert s["pct_change"] == pytest.approx((s["prediction"] - d["baseline"]) / d["baseline"] * 100)
    up = next(s for s in d["scenarios"] if s["key"] == "load_up_10")
    assert up["pct_change"] > 0


def test_scenarios_warn_outside_the_training_range(run):
    d = pr.scenarios(run, custom={"gross_load": 200, "operating_time": 150})
    custom = d["scenarios"][-1]
    assert custom["key"] == "custom" and custom["label"].startswith("Your scenario")
    text = " ".join(custom["warnings"])
    assert "outside the training range" in text and "impossible in one year" in text


def test_scenario_input_is_checked():
    assert pr.parse_changes(MultiDict({"gross_load": "10%", "operating_time": "-5"})) == {
        "gross_load": 10.0, "operating_time": -5.0}
    with pytest.raises(pr.PredictionError):
        pr.parse_changes(MultiDict({"gross_load": "lots"}))
    with pytest.raises(pr.PredictionError):
        pr.parse_changes(MultiDict({"gross_load": "-100"}))


# --- Week 6: pages, endpoints, exports with metadata, CLI, migration ----------


def test_endpoints_before_and_after_training(client, data):
    assert client.get("/api/model").status_code == 404
    page = client.get("/prediction").get_data(as_text=True)
    assert "No model trained yet" in page
    response = client.post("/prediction/train", follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "Trained 4 models" in html and "How good is the model?" in html
    assert client.get("/api/model").get_json()["split"]["test_year"] == 2021
    points = client.get("/api/model/predictions").get_json()["points"]
    assert len(points["actual"]) == len(points["predicted"]) == 31
    sens = client.get("/api/model/sensitivity?variable=gross_load&steps=10").get_json()
    assert len(sens["x"]) == 10
    scen = client.get("/api/model/scenarios?gross_load=20").get_json()
    assert scen["scenarios"][-1]["key"] == "custom"
    assert client.get("/api/model/sensitivity?variable=nope").status_code == 400
    assert client.get("/api/model/scenarios?gross_load=abc").status_code == 400


def test_prediction_downloads_carry_metadata(client, run):
    csv = client.get("/prediction/download?format=csv").get_data(as_text=True)
    header = csv.lstrip("﻿").splitlines()[0].split(",")
    assert header[-3:] == ["co2_mass", "predicted", "error"]
    book = openpyxl.load_workbook(io.BytesIO(client.get("/prediction/download?format=xlsx").data))
    assert book.sheetnames == ["predictions", "about"]
    about = {r[0]: r[1] for r in book["about"].iter_rows(values_only=True) if r and r[0]}
    assert about["train_years"] == "2018, 2019" and about["test_year"] == 2021
    assert about["generated_at"]
    assert any(k in about["model_parameters"] for k in ("alpha", "max_depth", "n_estimators"))
    assert "heat_input" in about
    scen = openpyxl.load_workbook(io.BytesIO(client.get("/prediction/scenarios/download?format=xlsx&gross_load=5").data))
    rows = list(scen["scenarios"].iter_rows(values_only=True))
    assert rows[1][0] == "Baseline (no change)" and rows[-1][0].startswith("Your scenario")
    record = json.loads(client.get("/prediction/model.json").data)
    assert record["best_model"] == run.best_model and record["split"]["set_aside_years"] == [2017]


def test_cli_trains_a_model(app, data):
    result = app.test_cli_runner().invoke(args=["model", "train"])
    assert result.exit_code == 0, result.output
    assert "Train 2018, 2019; validate 2020; test 2021; set aside 2017." in result.output
    assert "Chosen:" in result.output


def test_sidebar_and_assistant_know_the_page(client, app):
    html = client.get("/").get_data(as_text=True)
    assert 'href="/prediction"' in html and "Prediction &amp; Scenarios <span" not in html
    from app.services import assistant
    with app.test_request_context():
        assert assistant.navigate("/prediction")["status"] == "success"


def test_migration_creates_model_runs(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    upgrade_to(url)
    engine = create_engine(url)
    assert "model_runs" in inspect(engine).get_table_names()
    engine.dispose()


# --- Live demo: choose the years, predict one unit, explain the result -------


def test_chosen_years_train_a_new_model(data):
    frame, _ = pr.load_data()
    run = pr.train(years={"train": [2018], "validation": 2019, "test": 2020})
    info = pr.describe(run)
    assert info["split"]["mode"] == "chosen"
    assert (info["split"]["train_years"], info["split"]["validation_year"], info["split"]["test_year"]) == ([2018], 2019, 2020)
    assert info["split"]["set_aside_years"] == [2017, 2021]
    assert info["rows"]["train"] == 30


@pytest.mark.parametrize("years, message", [
    ({"train": [2020], "validation": 2018, "test": 2021}, "chronological"),
    ({"train": [2018, 2019], "validation": 2019, "test": 2021}, "must all differ"),
    ({"train": [2017], "validation": 2018, "test": 2019}, "only 1 records"),
])
def test_chosen_years_must_stay_chronological(data, years, message):
    with pytest.raises(pr.PredictionError, match=message):
        pr.train(years=years)


def test_year_form_on_the_page(client, data):
    client.post("/prediction/train")
    html = client.get("/prediction").get_data(as_text=True)
    assert "Train with different years" in html and 'name="train_years" value="2018"' in html
    bad = client.post("/prediction/train", data={"mode": "chosen", "train_years": ["2020"], "validation_year": "2018",
                                                  "test_year": "2021"}, follow_redirects=True).get_data(as_text=True)
    assert "Keep it chronological" in bad
    ok = client.post("/prediction/train", data={"mode": "chosen", "train_years": ["2018"], "validation_year": "2019",
                                                 "test_year": "2020"}, follow_redirects=True).get_data(as_text=True)
    assert "Trained 4 models on 2018 (validated on 2019)" in ok
    assert client.get("/api/model").get_json()["split"]["test_year"] == 2020
    client.post("/prediction/train", data={"mode": "auto"})
    assert client.get("/api/model").get_json()["split"]["mode"] == "automatic"


def _key(facility_id):
    frame, _ = pr.load_data()
    return int(frame[frame["facility_id"] == facility_id]["unit_key"].iloc[0])


def test_predict_a_real_unit_compares_with_the_real_value(run):
    d = pr.predict_one(run, _key(129))
    assert d["year"] == run.test_year and d["edited"] == []
    assert d["actual"] > 0 and d["error"] == pytest.approx(d["prediction"] - d["actual"])
    assert d["pct_error"] == pytest.approx(d["error"] / d["actual"] * 100)
    assert d["verdict"] in {"very close", "close", "off", "way off"}
    assert d["range"] is None or d["range"]["low"] <= d["range"]["high"]
    assert d["reasons"] and {r["kind"] for r in d["reasons"]} <= {"good", "bad", "info"}


def test_edited_inputs_are_a_what_if(run):
    key = _key(129)
    real = pr.predict_one(run, key)
    d = pr.predict_one(run, key, MultiDict({"gross_load": str(real["inputs"]["gross_load"] / 2)}))
    assert d["edited"] == ["gross_load"] and d["actual"] is None and d["verdict"] is None
    assert d["real_value"] == real["actual"] and d["prediction"] < real["prediction"]


def test_typical_unit_with_typed_inputs(run):
    d = pr.predict_one(run, None, MultiDict({"gross_load": "900000", "operating_time": "9000", "primary_fuel": "Coal"}))
    assert d["unit_key"] is None and d["actual"] is None
    assert any("impossible in one year" in w for w in d["warnings"])
    with pytest.raises(pr.PredictionError):
        pr.predict_one(run, None, MultiDict({"gross_load": "lots"}))
    with pytest.raises(pr.PredictionError):
        pr.predict_one(run, None, MultiDict({"has_pm_control": "maybe"}))


def test_missing_electricity_is_explained(run):
    d = pr.predict_one(run, _key(198))  # gross load not reported in 2021
    assert d["inputs"]["gross_load"] is None
    assert any(r["kind"] == "bad" and "no electricity" in r["text"] for r in d["reasons"])


def test_search_and_highlights(client, run):
    units = client.get("/api/model/units?q=plant 2").get_json()["units"]
    assert units and all("Plant 2" in u["name"] for u in units)
    h = client.get("/api/model/highlights?n=3").get_json()
    assert len(h["closest"]) == 3 and len(h["misses"]) == 3
    assert abs(h["closest"][0]["pct_error"]) <= abs(h["misses"][0]["pct_error"])
    assert all(u["reason"] for u in h["closest"] + h["misses"])
    p = client.get(f"/api/model/predict?unit={_key(129)}").get_json()
    assert p["verdict"] and p["reasons"]
    assert client.get("/api/model/predict?gross_load=abc").status_code == 400
    page = client.get("/prediction").get_data(as_text=True)
    assert "Try it: predict one unit" in page and "Biggest misses" in page
