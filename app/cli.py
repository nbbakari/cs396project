"""Flask CLI commands for loading data without the browser.

    flask campd fetch 2023 --state KY        retrieve and import one query
    flask campd load-years 2015 2025         retrieve and import a span of years
    flask campd attributes 2016              fill blank facility/unit attributes
    flask data pull-shared                   seed an empty database from the team's
                                             shared (Supabase) database
    flask data push-shared                   publish this database to the shared one
    flask traci load traci_2_2.xlsx          import EPA TRACI factors for CO2, SO2, NOx
    flask traci list                         show the stored TRACI factors

CLI imports skip the review page but go through the same validation, so every
rejected row is still recorded in the dataset's data-quality report.
"""

from __future__ import annotations

from typing import Optional

import click
from flask import Flask, current_app
from flask.cli import AppGroup

from app import db
from app.services.campd import CampdError, build_query, fetch_attributes, retrieve_annual
from app.services.ingest import (
    discard_staged,
    enrich_from_attributes,
    import_staged,
    stage_bytes,
)
from app.services.shared import SharedDataError, pull_shared, push_shared
from app.services.traci import SOURCE_URL, TraciError, factors_for, read_workbook, save_factors

campd_cli = AppGroup("campd", help="Retrieve data from the EPA CAMPD API.")
data_cli = AppGroup("data", help="Database maintenance.")
traci_cli = AppGroup("traci", help="EPA TRACI characterization factors.")
model_cli = AppGroup("model", help="The CO2 prediction model (Phase 2, week 4).")


def _fetch_and_import(
    year: int,
    *,
    state: Optional[str] = None,
    facility_ids: Optional[list[int]] = None,
    fuel_type: Optional[str] = None,
    unit_type: Optional[str] = None,
    control: Optional[str] = None,
    attributes: bool = True,
    name: Optional[str] = None,
) -> None:
    query = build_query(
        year,
        state=state,
        facility_ids=facility_ids,
        fuel_type=fuel_type,
        unit_type=unit_type,
        control_technology=control,
    )
    click.echo(f"Retrieving {query} ...")
    try:
        retrieval = retrieve_annual(query, include_attributes=attributes)
    except CampdError as exc:
        raise click.ClickException(str(exc)) from None
    for warning in retrieval.warnings:
        click.echo(f"  warning: {warning}")
    if retrieval.frame.empty:
        click.echo("  no records matched; nothing imported.")
        return
    click.echo(
        f"  {retrieval.emission_rows:,} emission rows, {retrieval.attribute_rows:,} "
        f"attribute rows in {retrieval.elapsed_seconds:.1f}s"
    )

    label = "-".join(str(v) for v in (year, state, fuel_type, unit_type) if v)
    staged = stage_bytes(
        retrieval.frame.to_csv(index=False).encode("utf-8"),
        original_filename=f"campd-annual-emissions-{label.replace(' ', '_')}.csv",
        extension="csv",
        source_type="api",
        dataset_name=name or f"CAMPD API {label.replace('-', ' / ')}",
        source_url=retrieval.source_url,
        query_params=retrieval.query_params,
    )
    try:
        dataset, result = import_staged(staged)
    except ValueError as exc:
        db.session.rollback()
        discard_staged(staged)
        click.echo(f"  nothing imported: {exc}")
        return
    stats = result.stats
    click.echo(
        f"  dataset #{dataset.id}: imported {stats['accepted_records']:,}, "
        f"rejected {stats['rejected_records']:,}, with warnings {stats['warning_records']:,}"
    )


@campd_cli.command("fetch")
@click.argument("year", type=int)
@click.option("--state", help="Two-letter state code, e.g. KY.")
@click.option("--facility", "facilities", help="Facility IDs, comma-separated.")
@click.option("--fuel", help='Unit fuel type, e.g. "Coal".')
@click.option("--unit-type", help='Unit type, e.g. "Combined cycle".')
@click.option("--control", help='Control technology, e.g. "Wet Limestone".')
@click.option("--no-attributes", is_flag=True, help="Skip the facility-attributes call.")
@click.option("--name", help="Dataset name.")
def fetch_command(year, state, facilities, fuel, unit_type, control, no_attributes, name):
    """Retrieve one year of annual emissions from CAMPD and import it."""
    facility_ids = [int(f) for f in facilities.split(",")] if facilities else None
    _fetch_and_import(
        year,
        state=state,
        facility_ids=facility_ids,
        fuel_type=fuel,
        unit_type=unit_type,
        control=control,
        attributes=not no_attributes,
        name=name,
    )


@campd_cli.command("load-years")
@click.argument("first", type=int)
@click.argument("last", type=int)
@click.option("--state", help="Limit to one state.")
def load_years_command(first, last, state):
    """Retrieve and import every year from FIRST to LAST inclusive."""
    for year in range(first, last + 1):
        _fetch_and_import(year, state=state)


@campd_cli.command("attributes")
@click.argument("year", type=int)
@click.option("--state", help="Limit to one state.")
def attributes_command(year, state):
    """Fill blank county, location, category, owner and dates from CAMPD attributes."""
    try:
        frame = fetch_attributes(build_query(year, state=state))
    except CampdError as exc:
        raise click.ClickException(str(exc)) from None
    facilities, units = enrich_from_attributes(frame)
    click.echo(f"Updated {facilities:,} facilities and {units:,} units from {len(frame):,} rows.")


def _shared_url() -> str:
    url = current_app.config.get("SHARED_DATABASE_URL")
    if not url:
        raise click.ClickException(
            "No shared database is configured; set SHARED_DATABASE_URL in .env."
        )
    return url


@data_cli.command("push-shared")
@click.confirmation_option(
    prompt="Publish this computer's database to the team's shared database?"
)
def push_shared_command():
    """Publish this computer's data to the shared (Supabase) database.

    Brings the shared schema up to date, inserts every dataset, facility,
    unit, record, provenance row and quality issue it lacks, and refreshes
    facility and unit attributes. Nothing is deleted; safe to re-run.
    """
    try:
        push_shared(_shared_url(), progress=click.echo)
    except SharedDataError as exc:
        raise click.ClickException(str(exc)) from None
    click.echo("Done.")


@data_cli.command("pull-shared")
def pull_shared_command():
    """Seed this computer's empty database from the shared database."""
    try:
        pull_shared(_shared_url(), progress=click.echo)
    except SharedDataError as exc:
        raise click.ClickException(str(exc)) from None
    click.echo("Done. The shared data is now stored on this computer.")


@traci_cli.command("load")
@click.argument("workbook", type=click.Path(exists=True, dir_okay=False))
@click.option("--version", help="TRACI version, if the workbook does not name it.")
def traci_load_command(workbook, version):
    """Import the CO2, SO2 and NOx air-emission factors from an EPA TRACI workbook.

    Download the workbook from the EPA TRACI page, e.g. the TRACI 2.2 file
    (see app/services/traci.py). Re-loading a workbook changes nothing.
    """
    try:
        factors = read_workbook(workbook, version=version)
    except TraciError as exc:
        raise click.ClickException(str(exc)) from None
    inserted, updated = save_factors(factors)
    db.session.commit()
    click.echo(
        f"TRACI {factors[0]['version']}: {len(factors)} factors read, "
        f"{inserted} added, {updated} updated."
    )


@traci_cli.command("list")
@click.option("--version", help="TRACI version (default: the latest stored).")
def traci_list_command(version):
    """Show the stored TRACI factors."""
    factors = factors_for(version)
    if not factors:
        raise click.ClickException(f"No TRACI factors stored. Get them from {SOURCE_URL}")
    for f in factors:
        click.echo(
            f"TRACI {f.version}  {f.campd_metric:<9} {f.pollutant_name:<16} "
            f"{f.impact_category:<34} {f.factor_value:<22.10g} {f.factor_unit}"
        )


def register_cli(app: Flask) -> None:
    app.cli.add_command(campd_cli)
    app.cli.add_command(data_cli)
    app.cli.add_command(traci_cli)
    app.cli.add_command(model_cli)


@model_cli.command("train")
def model_train_command():
    """Train the baseline and three models, choose one, save it."""
    from app.services import prediction

    try:
        run = prediction.train()
    except prediction.PredictionError as exc:
        raise click.ClickException(str(exc))
    info = prediction.describe(run)
    split = info["split"]
    click.echo(f"Train {', '.join(map(str, split['train_years']))}; validate {split['validation_year']}; "
               f"test {split['test_year']}; set aside {', '.join(map(str, split['set_aside_years'])) or 'none'}.")
    for name, m in info["metrics"].items():
        t = m["test"]
        click.echo(f"  {name:9s} test MAE {t['mae']:>12,.0f}  RMSE {t['rmse']:>12,.0f}  R2 {t['r2']:.3f}")
    click.echo(f"Chosen: {info['best_label']} (lowest validation RMSE). Saved {info['file']}.")
