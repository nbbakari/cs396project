"""Week 3 visualization dashboard: every chart uses the shared analysis
engine, so blanks stay missing, rates are ratios of totals and TRACI uses the
stored factors. Expected numbers are worked out by hand from tests/test_analysis.ROWS."""

import pytest

from app.services import assistant
from tests.test_analysis import ROWS, _import
from tests.test_impacts import factors  # noqa: F401 - TRACI 2.2 factors fixture

KG = 907.18474


@pytest.fixture
def data(app, factors):  # noqa: F811
    return _import(ROWS)


def get(client, url, status=200):
    response = client.get(url)
    assert response.status_code == status, response.get_data(as_text=True)
    return response.get_json()


def test_page_is_a_phase_2_page(client, data):
    html = client.get("/visualizations").get_data(as_text=True)
    assert "Emissions at a glance" in html and "Phase 2: Data Analysis" in html
    assert "Electricity generated" in html and "Carbon dioxide (CO₂) emitted" in html  # plain names
    assert 'href="/visualizations"' in html and "Visualization Dashboard <span" not in html
    assert "/api/viz/map" in html


def test_trend_totals_and_record_counts(client, data):
    d = get(client, "/api/viz/timeseries?metric=co2_mass")
    line = d["series"][0]
    assert line["x"] == [2020, 2021, 2022]
    assert line["y"] == [4000, 1000, 4200]  # unit 2's blank CO2 adds nothing
    assert line["records"] == [2, 1, 4]
    split = get(client, "/api/viz/timeseries?metric=co2_mass&group=state")
    assert [s["name"] for s in split["series"]] == ["WV", "KY"]  # largest total first: 5,700 vs 3,500


def test_rates_match_the_compare_page(client, data):
    d = get(client, "/api/viz/bar?metric=co2_intensity&by=state&year=2022")
    assert d["labels"] == ["WV", "KY"]
    # KY: (1500 + 0) / (2000 + 0); unit 2 left CO2 blank, so its 500 MWh are not used.
    assert d["values"] == [pytest.approx(0.9), pytest.approx(0.75)]
    page = get(client, "/api/analysis/compare?year=2022&by=state&metric=co2_intensity")
    assert [g["value"] for g in page["groups"]] == d["values"]


def test_distribution_leaves_blanks_out_and_keeps_real_zeros(client, data):
    d = get(client, "/api/viz/distribution?metric=co2_mass&year=2022")
    assert sorted(d["values"]) == [0, 1500, 2700]
    assert (d["count"], d["missing"], d["zeros"]) == (3, 1, 1)


def test_scatter_uses_every_complete_unit_year(client, data):
    d = get(client, "/api/viz/scatter?x=heat_input&y=co2_mass&year=2022")
    assert (d["count"], d["left_out"]) == (3, 1)
    assert sorted(zip(d["points"]["x"], d["points"]["y"])) == [(0, 0), (18000, 1500), (27000, 2700)]
    assert d["r"] == pytest.approx(1.0, abs=0.01)


def test_correlation_uses_complete_rows_only(client, data):
    d = get(client, "/api/viz/correlation")
    assert (d["count"], d["left_out"]) == (6, 1)
    assert d["matrix"][0][0] == pytest.approx(1.0)


def test_map_skips_facilities_without_a_location(client, data):
    d = get(client, "/api/viz/map?metric=co2_mass&year=2022")
    assert d["facilities"] == 0 and d["no_location"] == 2


def test_traci_uses_the_stored_factors_in_kg(client, data):
    d = get(client, "/api/viz/traci")
    assert d["version"] == "2.2" and d["years"] == [2020, 2021, 2022]
    cats = {c["key"]: c for c in d["categories"]}
    assert len(cats) == 4
    acid = cats["acidification"]
    assert acid["unit"] == "kg SO2 eq" and acid["label"] == "Acidification (acid rain)"
    assert acid["values"][2] == pytest.approx((10 + 0 + 27) * KG + (6 + 0 + 9) * KG * 0.7)
    assert acid["left_out"] == [0, 0, 1]
    assert "not measured harm" in d["note"]


def test_exact_fuel_and_shared_filters(client, data):
    d = get(client, "/api/viz/distribution?metric=co2_mass&year=2022&fuel=Coal")
    assert sorted(d["values"]) == [1500, 2700]
    assert get(client, "/api/viz/bar?state=WV&year=2022")["labels"] == ["WV"]


@pytest.mark.parametrize("url", [
    "/api/viz/bar?metric=nope", "/api/viz/bar?by=planet", "/api/viz/bar?limit=abc",
    "/api/viz/timeseries?group=planet", "/api/viz/scatter?x=nope", "/api/viz/map?state=Kentucky",
])
def test_bad_parameters_are_json_errors(client, data, url):
    assert "error" in get(client, url, 400)


def test_assistant_can_open_the_dashboard(app):
    with app.test_request_context():
        result = assistant.navigate("/visualizations", "state=OH")
        assert result["status"] == "success" and result["opens"] == "Visualization Dashboard"


def test_summary_headline_numbers(client, data):
    d = get(client, "/api/viz/summary?year=2022")
    assert (d["records"], d["facilities"], d["units"], d["years"]) == (4, 2, 4, [2022])
    assert d["co2_mass"] == 4200 and d["gross_load"] == 5500
    assert d["co2_intensity"] == pytest.approx(4200 / 5000)  # unit 2's load has no CO2 to pair with


def test_rankings_carry_total_and_reference(client, data):
    totals = get(client, "/api/viz/bar?metric=co2_mass&year=2022")
    assert totals["kind"] == "total" and totals["total"] == 4200
    rates = get(client, "/api/viz/bar?metric=co2_intensity&year=2022")
    assert rates["kind"] == "rate" and rates["reference"]["value"] == pytest.approx(0.84)
