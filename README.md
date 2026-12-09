# epaData

**EPA Data Management, Evaluation, and Visualization System** — a Flask web
application for retrieving, validating, storing, searching, comparing and
downloading U.S. power-sector emissions data published by the Environmental
Protection Agency.

Data comes from the EPA **Clean Air Markets Program Data (CAMPD)** service,
either retrieved directly from the CAMPD API or uploaded as CSV/Excel extracts,
and is normalised into a relational SQLite database. Every record is traceable
to the retrieval or upload it came from, and every source row that was not
imported is kept in a data-quality report.

Built for CS396 coursework.

## Contents

- [Project status](#project-status)
- [Features](#features)
- [Quick start](#quick-start)
- [Reproducing the results](#reproducing-the-results)
- [Team setup](#team-setup)
- [Environment variables](#environment-variables)
- [Loading data](#loading-data)
- [Pages](#pages)
- [Search reference](#search-reference)
  - [Description-based search](#description-based-search)
- [Validation rules](#validation-rules)
- [Data model](#data-model)
- [Units, assumptions and limitations](#units-assumptions-and-limitations)
- [Phase 2: analytical data layer](#phase-2-analytical-data-layer)
- [Phase 2: statistics, comparisons and TRACI impacts](#phase-2-statistics-comparisons-and-traci-impacts)
- [Phase 2: prediction, sensitivity and scenarios](#phase-2-prediction-sensitivity-and-scenarios)
- [AI assistant](#ai-assistant)
- [Glossary](#glossary)
- [JSON API](#json-api)
- [Running the tests](#running-the-tests)
- [Project structure](#project-structure)
- [Deploying online (Render)](#deploying-online-render)
- [Troubleshooting](#troubleshooting)
- [Data sources and attribution](#data-sources-and-attribution)

## Project status

| Phase | Scope | Status |
| --- | --- | --- |
| **1. Data management** | Retrieval, upload, validation, storage, search, display, download | **Complete** |
| **2. Analysis** | Descriptive statistics, comparisons, visualization, TRACI impact indicators, prediction, sensitivity and scenario analysis | **Complete**: [analytical data layer](#phase-2-analytical-data-layer), [statistics, comparisons and TRACI impacts](#phase-2-statistics-comparisons-and-traci-impacts), interactive visualizations, [prediction, sensitivity and scenarios](#phase-2-prediction-sensitivity-and-scenarios) |

## Features

| Requirement | How epaData meets it |
| --- | --- |
| **Data retrieval** | Retrieval page calls the CAMPD API on the server with filters for reporting year, state, facility, fuel type, unit type and control technology. Facility attributes (county, coordinates, source category, owner/operator, operation and retirement dates) are fetched and merged. The API key lives only in the server environment. |
| **Retrieval provenance** | Each retrieval stores the endpoint, query parameters, date, record counts and reporting years, plus the raw response as a CSV file. |
| **File upload** | Drag-and-drop or file picker for `.csv` and `.xlsx`; extension and size (32 MB) checked; file read with pandas; columns mapped to the schema; preview and validation report; **approve or cancel**; original file kept. |
| **No silent discards** | Every rejected or modified row is recorded with its source row number, field, reason and the original row, and is downloadable as a report. |
| **Database** | SQLite via SQLAlchemy 2.0 and Alembic migrations, with foreign keys enforced, unique constraints on facility-unit and unit-year, CHECK constraints on impossible values, and indexes on searched columns. |
| **Search** | 13 basic filters, 6 range filters, multi-criteria combinations, top-N/bottom-N, facility-level totals, group-and-rank (e.g. top emitter per state), facility/unit comparison and historical (multi-year) search. Results are paginated, sortable, linked to detail pages, downloadable, and fully described by the URL. |
| **Description-based search** | Type a request such as *"Find coal units in Kentucky with high CO2 emissions"* in the explorer. A rule-based interpreter (no external service) turns it into ordinary search filters, shows how each phrase was read and which words it did not use, and fills in the filter form so the search can be adjusted. See [Description-based search](#description-based-search). |
| **Display** | Dashboard, retrieval, upload/review, explorer, compare, facility, unit, dataset and download pages. |
| **Download** | CSV (and Excel) for complete datasets, search results, selected facilities or units, valid records, invalid-record reports, warnings and provenance. |

## Quick start

Requires **Python 3.10+** (developed on 3.12) and Git.

```bash
git clone https://github.com/nbbakari/cs396project.git
cd cs396project

python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env                 # Windows: Copy-Item .env.example .env

flask run                            # http://127.0.0.1:5000/
```

The local database (`data/epadata.db`) is created and migrated automatically
on the first page load (`flask db upgrade` does the same by hand). It starts
empty: load the team's shared data from the dashboard, or add your own from
the **Data Retrieval** and **Upload** pages ([Loading data](#loading-data)).

Use `flask run --port 5001` if port 5000 is taken (on macOS it is often used by
AirPlay Receiver).

To use the **Ask AI** panel, paste a free Gemini API key on the **Settings**
page ([AI assistant](#ai-assistant)). Everything else works without it.

## Reproducing the results

These steps need no CAMPD API key and no access to the team's shared
database: the data comes from the files in [`sample_data/`](sample_data/).
They were checked on Ubuntu 24.04 with Python 3.12 on a fresh virtual
environment and an empty database.

**System requirements:** Linux, macOS or Windows; Python 3.10 or newer; about
300 MB of disk for the virtual environment; internet access only for
`pip install` (and for the optional live retrieval in step 6).

1. **Get the code.** Unzip the submission (or `git clone
   https://github.com/nbbakari/cs396project.git`) and open a terminal in the
   project folder, the one containing `run.py`.
2. **Set up the environment.**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   cp .env.example .env             # Windows: Copy-Item .env.example .env
   ```

   `.env` needs no changes for these steps. Its `SHARED_DATABASE_URL` line is
   a placeholder and is only used by the optional team features.
3. **Run the automated tests.** `python -m pytest`. Expected: `263 passed`.
4. **Start the app.** `flask run`, then open <http://127.0.0.1:5000/>. The
   database `data/epadata.db` is created on the first page load and starts
   empty.
5. **Load the sample data.** Open **File Intake & Validation**, drop in each
   file below, check the review page, and press **Approve import**:

   | File | Expected on the review page and after approval |
   | --- | --- |
   | `sample_data/campd_annual_emissions_2024.csv` | 4,024 rows, 4,024 imported, 0 rejected, 773 imported with a warning (units that did not run, whose blank metrics are recorded as 0) |
   | `sample_data/campd_annual_emissions_KY_2015-2020.csv` | 408 rows for 2015, 2018, 2019 and 2020, all imported, 61 with a warning |
   | `sample_data/sample_with_errors.csv` | 10 rows, 3 imported (2 with a warning), 7 rejected: one each of `missing_key`, `negative_value` and `duplicate_in_file`, two `invalid_value` and two `out_of_range` |

   The dashboard then shows 4,435 records for 1,333 facilities and 4,054
   units. Each dataset page shows its provenance and its data-quality report,
   and **Export & Downloads** offers the valid records, the invalid-record
   report and the provenance as CSV.
6. **Try the searches.** In **Data Explorer**:

   | Try | Expected |
   | --- | --- |
   | Type *Find coal units in Kentucky with high CO2 emissions* in the description box | Read as primary fuel "coal", state KY and CO₂ ≥ 2,620,000 short tons (the top quarter); 49 unit-years, led by Trimble County unit 2 in 2015 (5,327,182 tons) |
   | Example search *Top 10 facilities by CO₂ (2024)* | 10 facility totals for 2024, highest CO₂ first |
   | Example search *Top CO₂ facility in each state (2024)* | one facility per state |
   | Click a facility, then a unit | Location, owner, controls, the yearly history table and chart |

7. **Optional: live retrieval.** Open **Data Retrieval**, follow the link to
   request a free CAMPD API key (it arrives by email), paste it into the box,
   and retrieve a year that is not loaded yet (for example 2023). A national
   year takes 5 to 60 seconds and goes to the same review page.

To start again from an empty database, stop the app and delete
`data/epadata.db`.

## Team setup

The team keeps one **shared database** on Supabase with the common data
(2015–2025, about 47,000 records). Each person's app works on its **own local
SQLite file**: it is seeded from the shared database once, and after that
everything you retrieve or upload stays on your computer.

For a teammate starting from a fresh clone:

1. `git pull`, create the virtual environment and `pip install -r requirements.txt`.
2. In `.env`, set `SHARED_DATABASE_URL` to the Supabase connection string the
   team shares. (An old `DATABASE_URL=postgresql://...` line also works; the app
   reads it as the shared database and still stores its own data in SQLite.)
3. `flask run`, open <http://127.0.0.1:5000/> and press **Load shared data** on
   the dashboard (about a minute). Or run `flask data pull-shared`.
4. To retrieve from the EPA, open **Data Retrieval**: it links to the EPA's
   key request form and has a box to paste your key. No code or `.env` editing.

To publish your local data to the team (for example after loading a new
year), run `flask data push-shared`. It brings the shared schema up to date
and inserts only what the shared copy lacks, refreshing facility and unit
details; it never deletes. Uploaded files and data still awaiting review are
never published.

To start over from the shared data, stop the app, delete `data/epadata.db`
and start it again.

## Environment variables

Configuration is read from `.env` in the project root by `python-dotenv`.
`.env` is git-ignored and must never be committed.

| Variable | Required | Description |
| --- | --- | --- |
| `FLASK_APP` | Yes | Leave as `run.py`. |
| `FLASK_DEBUG` | No | `1` for the auto-reloading development server. |
| `SECRET_KEY` | Yes | Flask session signing key; any long random string. |
| `CAMPD_API_KEY` | For retrieval | Your EPA CAMPD API key. Usually set from the **Settings** page, which writes it here. Used only server-side, in a request header. |
| `SHARED_DATABASE_URL` | For team data | The team's Supabase connection string, used to seed an empty local database and by `flask data push-shared`. |
| `DATABASE_URL` | No | A different SQLite file for the app's own data. A PostgreSQL URL here is treated as `SHARED_DATABASE_URL` (older `.env` files). |
| `UPLOAD_FOLDER` | No | Where original files and API responses are kept. Default `data/uploads`. |
| `MAX_UPLOAD_MB` | No | Upload size limit in MB. Default `32`. |
| `CAMPD_API_BASE_URL` | No | Defaults to `https://api.epa.gov/easey`. |
| `GEMINI_API_KEY` | For the AI assistant | Your Google Gemini API key. Usually set from the **Settings** page, which writes it here. |
| `GEMINI_MODEL` | No | Gemini model for the AI assistant. Default `gemini-3.5-flash-lite`; change it if you hit a quota limit. |

**Getting a CAMPD API key:** open **Data Retrieval** (or **Settings**) in the
app. It links to the EPA's
[key request form](https://www.epa.gov/power-sector/cam-api-portal#request-api-key);
the key is free and arrives by email within a minute. Paste it into the box:
the app checks it with the EPA and saves it as `CAMPD_API_KEY` in this
computer's `.env`. Pages only ever show its last four characters; the key is
never sent to the browser, written to a URL or log, stored in the database, or
committed to Git.

## Loading data

### In the browser

1. **Data Retrieval** — choose a year and optional filters, then *Retrieve*.
   A full national year takes 10–60 seconds.
2. **File Intake & Validation** — drag in a CAMPD CSV/XLSX export.

Both lead to the **review page**: summary counts, column mapping, every issue
found, and a preview. Approve to import, or discard. Approved imports appear
under **Export & Downloads** with their provenance and quality report.

### From the command line

CLI imports skip the review page but use the same validation, so their
quality reports are complete.

```bash
flask campd fetch 2023 --state KY                 # one query
flask campd fetch 2023 --fuel Coal --unit-type "Tangentially-fired"
flask campd load-years 2015 2025                  # every year in a range
flask campd attributes 2016                       # fill blank county/location/dates
```

The CAMPD API allows about one request per second per key; the client spaces
its calls and retries rate-limited requests automatically.

### From the shared database

```bash
flask data pull-shared      # seed an empty local database (same as the dashboard button)
flask data push-shared      # publish this database to the shared one (asks to confirm)
```

Dataset IDs are preserved, so dataset numbers match across the team. A shared
database still on the original schema is also accepted; provenance records are
then created from what that schema stored.

## Pages

| Page | URL | Contents |
| --- | --- | --- |
| Dashboard | `/` | Introduction, coverage (facilities, units, records, states, years, rejected rows), per-year summary, data sources, navigation, recent imports |
| Data retrieval | `/retrieve` | CAMPD filters, retrieval status, pending reviews, retrieval history with query parameters and counts |
| Upload | `/upload` | Drag-and-drop upload, supported formats, required columns, validation rules |
| Review | `/review/<id>` | Validation report, column mapping, issues, preview, approve/discard |
| Data explorer | `/explorer` | Plain-English search box, search form, example searches, query description, sortable paginated results, selection, chart |
| Compare | `/compare` | Up to 8 units or facilities year by year on any metric, with chart and table |
| Facility | `/facility/<id>` | Location, units, annual totals, chart |
| Unit | `/unit/<key>` | Identification, fuel, operating dates, history chart, every annual record with controls, programs and source dataset |
| Dataset | `/dataset/<id>` | Provenance, counts, downloads, paginated data-quality report |
| Downloads | `/downloads` | Search, selection, dataset, report and provenance downloads |
| Settings | `/settings` | CAMPD API key (check, save, replace, remove), local database, loading shared data |
| Data sources | `/data-sources` | Where the data comes from: CAMPD, the stored TRACI factors, imports by source type, every loaded dataset |
| Coverage | `/coverage` | Facilities, units, records and states loaded; records per reporting year and the top 10 states by facilities (charts with titled axes) |
| Descriptive statistics | `/analysis/statistics` | Phase 2: count, missing, mean, std dev, min, Q1, median, Q3, max, IQR (plus P5/P10/P90/P95, 95% CI, skewness, outliers) of every variable and TRACI impact; optionally by year, state, fuel or unit type; CSV/Excel/JSON |
| Compare and rank | `/analysis/compare` | Phase 2: facilities, states, fuels, unit types or years on one variable: rank, percentile, z-score, absolute and % difference from a reference, Kruskal–Wallis test; CSV/Excel/JSON |
| TRACI impact assessment | `/analysis/impacts` | Phase 2: potential impacts by TRACI category (kg CO₂/SO₂/PM2.5/O₃ eq, and per MWh), each pollutant's share, the method with factors, a record checked by hand, totals by state/fuel/unit type/year/facility; CSV/Excel/JSON |
| Visualization dashboard | `/visualizations` | Phase 2: Plotly charts on the shared analysis engine: trends by year, rankings, histogram and box plots, scatter and correlation heat map, a facility map, TRACI impacts by year. Titles, units, legends, tooltips; PNG and CSV download on every chart; filters kept in the URL |
| Prediction & scenarios | `/prediction` | Phase 2: trains a baseline, ridge, decision tree and random forest on earlier years and tests on the latest; metrics, predicted vs real, what the model relies on; one-variable-at-a-time sensitivity; scenarios with % change and out-of-range warnings; downloads with model metadata |
| Analytical dataset builder | `/analysis` | Phase 2: choose records (year range, state, facility, unit, fuel, unit type, controls, program, minimum operating time or gross load); counts of records, facilities, units, states and years; missing-value summary for every variable; variable definitions; preview with derived indicators and year-over-year change; CSV, Excel (with definitions) and saved-configuration downloads; the stored TRACI factors |

## Search reference

Every explorer search is a URL, so it can be bookmarked, shared or downloaded.
The **Download CSV** button on the explorer and `/download/records` accept the
same parameters and return exactly the rows the search shows.

**Basic filters.** Text filters ignore case. "Contains" filters also accept
`none` (no value), `any` (has a value) and `not <text>` (does not contain the
text, including blanks; e.g. `nox_control=not selective catalytic`).

| Parameter | Matches |
| --- | --- |
| `facility_id` | EPA facility ID(s), comma-separated |
| `facility_name`, `county` | contains |
| `unit_id` | EPA unit ID, exact |
| `state` | state code(s), comma-separated |
| `year` | year(s), comma-separated; or `year_min` / `year_max` |
| `primary_fuel`, `secondary_fuel`, `unit_type` | contains |
| `owner`, `so2_control`, `nox_control`, `pm_control`, `hg_control`, `program` | contains |
| `unit`, `dataset` | internal unit key(s) / dataset ID(s) |

**Ranges** (inclusive; use `_min` and/or `_max`): `op_time` (hours),
`gross_load` (MWh), `heat_input` (MMBtu), `co2`, `so2`, `nox` (short tons).

**Result shape**

| Parameter | Effect |
| --- | --- |
| `level=facility` | One row per facility-year, metrics summed over its units. Range filters then apply to the totals (operating time still filters units). |
| `sort`, `order` | Column and `asc`/`desc`. |
| `limit` | Top-N (`order=desc`) or bottom-N (`order=asc`). |
| `group_by`, `per_group` | Rank within each `state`, `year`, `primary_fuel`, `unit_type` or `facility`. |
| `page`, `per_page` | Pagination (10/25/50/100). |

**Examples** (also one click away under *Example searches* in the explorer):

| Question | Query string |
| --- | --- |
| Coal units in KY in 2025 with CO₂ > 500,000 tons | `state=KY&year=2025&primary_fuel=coal&co2_min=500000` |
| Top 10 facilities by CO₂ | `level=facility&year=2025&sort=co2_mass&limit=10` |
| Top 20 units by gross generation | `year=2025&sort=gross_load&limit=20` |
| Lowest-SO₂ units that ran > 5,000 h | `year=2025&op_time_min=5000&sort=so2_mass&order=asc&limit=10` |
| Top CO₂ facility in each state | `level=facility&year=2025&group_by=state&sort=co2_mass` |
| Highest-generation natural-gas units | `primary_fuel=natural gas&year=2025&sort=gross_load&limit=10` |
| One unit from 2015 to 2025 | `facility_id=6002&unit_id=1&year_min=2015&year_max=2025&sort=reporting_year&order=asc` |

The explorer also shows each search as a readable query, for example:

```
WHERE state_code = 'KY'
  AND reporting_year = 2025
  AND primary_fuel CONTAINS 'coal'
  AND co2_mass >= 500,000
ORDER BY co2_mass DESC
```

### Description-based search

The box at the top of the explorer accepts a plain-English request. The
explorer reads it as search parameters, redirects to that search's URL (which
keeps the description as `q`), and lists how each phrase was read, for example:

| Phrase | Read as |
| --- | --- |
| `coal` | Primary fuel contains "coal" |
| `Kentucky` | State is Kentucky (KY) |
| `high CO2 emissions` | CO₂ ≥ 2,680,000 short tons: the top quarter of matching unit-years |

The interpreter is rule-based (`app/services/describe.py`), so it runs offline,
gives the same answer every time, and every condition it adds is visible and
editable in the filter form. It recognises:

| Kind of phrase | Examples | Becomes |
| --- | --- | --- |
| States | `Kentucky`, `West Virginia`, `KY`, `IN and OH` | `state`; lower-case codes that are words (`in`, `or`, `me`) are left alone |
| Places and names | `Mercer County`, `named "Gaston"`, `facility 3`, `unit 1`, `owned by Duke Energy`, a leftover word that matches up to 25 facility names (`Barry`) | `county`, `facility_name`, `facility_id`, `unit_id`, `owner` |
| Fuels and unit types | `coal`, `natural gas`, `oil as backup fuel`, `combined cycle`, `peakers`, `boilers` | `primary_fuel`, `secondary_fuel`, `unit_type` |
| Controls and programs | `with SCR`, `without scrubbers`, `low NOx burners`, `baghouse`, `mercury controls`, `uncontrolled`, `RGGI`, `Acid Rain Program` | control filters (`any`, `none`, `not …`), `program` |
| Years | `2023`, `between 2015 and 2020`, `since 2020`, `before 2018`, `last year`, `last 3 years` | `year`, `year_min`, `year_max` (relative years count back from the latest year on file) |
| Quantities | `more than 5,000 hours`, `SO2 below 500 tons`, `CO2 over 1.5 million tons`, `between 100,000 and 1,000,000 MWh`, `heat input > 5,000,000 MMBtu` | range filters; the unit (tons, MWh, MMBtu, hours) or a named measure picks the column |
| Rankings | `top 10`, `highest NOx`, `10 largest CO2 emitters`, `lowest SO2`, `in each state`, `per fuel type`, `by gross load` | `sort`, `order`, `limit`, `group_by`, `per_group`; "highest" without a number returns 10 rows |
| Relative levels | `high CO2`, `low SO2 and NOx`, `high-emitting`, `large units` | a range at the top (or bottom) quarter of the rows the other conditions match, computed from the data |
| Size and level | `largest`, `big` (gross load); `plants`, `facilities` | facility totals (`level=facility`) unless units are mentioned |

Assumptions it states on the page when it makes them: "emissions" with no
pollutant named means CO₂; "lowest …" rankings and "low …" levels only count
units that operated, so idle units with zero emissions don't fill the list;
results can be ranked by one measure at a time. Mercury emissions are not in
the annual data, and words such as "cleanest" or "retired" have no matching
filter; these produce a short explanation instead of a guess.

## Validation rules

Implemented in `app/services/validation.py`. Row numbers count the header as row 1.

**Rejected** (not imported; listed in the report with the original row):

| Issue type | Rule |
| --- | --- |
| `missing_key` | Facility ID, unit ID or year is blank |
| `invalid_value` | Key is not a whole number, or a metric is not a number |
| `out_of_range` | Year before 1995 (start of CAMPD reporting) or in the future; operating time above 8,784 h |
| `negative_value` | Operating time, gross/steam load, heat input or CO₂/SO₂/NOₓ mass below 0 |
| `duplicate_in_file` | Same facility, unit and year as a later row (the later row is kept) |
| `already_stored` | That unit-year is already in the database (the stored record is kept) |

**Imported with a warning:**

| Issue type | Rule |
| --- | --- |
| `defaulted_to_zero` | A required metric was blank and recorded as 0 |
| `invalid_value` / `out_of_range` | Invalid state code, coordinate or date — left blank |
| `truncated` | Text longer than its database column |

A missing **required column** (facility ID, unit ID or year) blocks the whole
file; a missing metric column is shown on the review page before approval.

## Data model

```
Dataset 1──* AnnualRecord *──1 Unit *──1 Facility
   ├──1 DataProvenance
   ├──1 UploadedFile
   └──* DataQualityIssue

TraciFactor   (reference data: EPA TRACI factors for CO2, SO2, NOx to air)
```

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `datasets` | One import: name, source, reporting year, date, file name, raw/accepted counts, notes | |
| `facilities` | EPA facility ID, name, state, county, latitude, longitude, source category | PK = EPA facility ID |
| `units` | Internal key, facility, EPA unit ID, type, primary/secondary fuel, owner/operator, operating and retirement dates | unique (facility, EPA unit ID) |
| `annual_records` | One unit-year: operating time, gross/steam load, heat input, CO₂/SO₂/NOₓ mass, SO₂/NOₓ/PM/Hg controls, program codes, and `missing_metrics` (metrics that were blank in the source) | unique (unit, year); CHECK non-negative, year range, hours ≤ 8,784 |
| `uploaded_files` | The file as received (or saved API response): stored name, size, SHA-256, status `staged`/`imported`/`discarded` | |
| `data_provenance` | Per dataset: source, endpoint, query parameters, file hash, years, raw/accepted/rejected/warning counts | unique dataset |
| `data_quality_issues` | Per problem row: source row, severity, type, field, message, raw keys, original row (JSON) | index (dataset, severity) |
| `traci_factors` | TRACI version, pollutant name, CAS number, CAMPD column, medium, impact category, factor value and unit, source | unique (version, pollutant, medium, category) |

Foreign keys cascade on delete. SQLite does not enforce foreign keys by
default; the app turns enforcement on for every connection. Deleting a dataset
removes its records, report and stored file, then any units and facilities
left with no records.

Indexed for search: facility name, state and county; unit ID, type and primary
fuel; reporting year, operating time, gross load, heat input and CO₂/SO₂/NOₓ mass.

Schema changes are managed with Flask-Migrate:

```bash
flask db migrate -m "describe the change"   # review the script it writes!
flask db upgrade
flask db check                              # confirms models and migrations match
```

## Units, assumptions and limitations

**Units (as reported by CAMPD):** operating time in hours; gross load in MWh;
steam load in 1000 lb; heat input in MMBtu; CO₂, SO₂ and NOₓ mass in short tons.
Downloads put the unit in each column name (e.g. `co2_mass_short_tons`).

**Assumptions**

- CAMPD *apportioned annual* emissions are used: one row per unit per year.
- A blank required metric is recorded as 0 and flagged. CAMPD leaves metrics
  blank for units that did not operate, and leaves CO₂/SO₂ blank for units
  that report only NOₓ (e.g. ozone-season programs); in those cases 0 means
  "not reported", not "measured zero". The warning in the quality report marks them,
  and `annual_records.missing_metrics` lists them, so Phase 2 analysis treats
  them as missing values rather than zeros.
- A unit's type and fuels are those of the **latest** reporting year imported;
  per-year controls and program codes are kept on each annual record.
- Facility-level totals sum the units' values for a year. Operating time is
  not summed (it is per unit); in comparisons, facility operating time is the
  average across units.
- Retirement dates are parsed from CAMPD's `operatingStatus` text
  (e.g. "Operating (Retired 06/01/2020)").

**Limitations**

- Hourly data, mercury (Hg) and emission rates are not stored in Phase 1.
- Historical fuel switches (e.g. coal-to-gas) are not tracked per year on the unit.
- Retrieval runs during the web request (no background job queue); a full
  national year takes up to about a minute.
- Datasets imported before row-level quality tracking (copied from the earlier
  PostgreSQL database) have counts but no per-row issues or stored original file.
- There is no user authentication; the app is intended for local, single-team
  use. Anyone who can open the app can change its saved API key.
- The shared database is a starting point, not a live sync: data a teammate
  adds locally reaches others only when it is pushed and they reload.

## Phase 2: analytical data layer

### TRACI characterization factors

The `traci_factors` table holds EPA TRACI 2.2 factors, read from EPA's workbook
[`traci_2_2.xlsx`](https://www.epa.gov/system/files/documents/2024-01/traci_2_2.xlsx)
(updated 2022-03-02). Only air-emission factors that match a CAMPD pollutant
**by exact TRACI substance name** are stored. NOx maps only to TRACI's
`NITROGEN OXIDES`, never to `NITROGEN DIOXIDE` or `NITRIC OXIDE`. The
migration seeds these six factors, so every database has them with no extra step:

| CAMPD column | TRACI substance | Impact category (shown in the app as) | Factor | Unit |
| --- | --- | --- | --- | --- |
| `co2_mass` | CARBON DIOXIDE | Global Climate: *Global warming potential (climate change)* | 1 | kg CO2 eq / kg substance |
| `so2_mass` | SULFUR DIOXIDE | Acidification: *Acidification (acid rain)* | 1 | kg SO2 eq / kg substance |
| `so2_mass` | SULFUR DIOXIDE | HH Particulate: *Particulate matter formation (fine dust and soot that harm breathing)* | 0.0611 | PM2.5 eq / kg substance |
| `nox_mass` | NITROGEN OXIDES | Acidification: *Acidification (acid rain)* | 0.7 | kg SO2 eq / kg substance |
| `nox_mass` | NITROGEN OXIDES | HH Particulate: *Particulate matter formation (fine dust and soot that harm breathing)* | 0.00722 | PM2.5 eq / kg substance |
| `nox_mass` | NITROGEN OXIDES | Photochemical Oxidation Formation: *Photochemical ozone formation (smog)* | 24.79 | kg O3 eq / kg substance |

```bash
flask traci load traci_2_2.xlsx   # re-import from EPA's workbook (re-running changes nothing)
flask traci list                  # show the stored factors
```

### Missing values

CAMPD leaves a metric blank when it was not reported. Phase 1 stores the blank
as 0, because the column needs a number, and lists it in
`annual_records.missing_metrics`. Existing records were flagged from their
`defaulted_to_zero` warnings when the migration ran. The analysis layer
(`app/services/analysis.py`) turns those zeros back into missing values. An
indicator whose input is missing, or whose denominator is 0, is missing too.
Nothing undefined is reported as 0. Without this, a unit-year with a blank CO₂
but a real gross load (common for units that report only NOₓ) would show a CO₂
intensity of 0 and rank as the cleanest unit.

### Derived indicators

| Indicator | Definition | Unit |
| --- | --- | --- |
| `co2_intensity`, `so2_intensity`, `nox_intensity` | mass ÷ gross load | short tons/MWh |
| `heat_rate` | heat input ÷ gross load | MMBtu/MWh |
| `operating_utilization` | operating time ÷ hours in the year (8,760; 8,784 in a leap year) | share of the year |
| `average_load` | gross load ÷ operating time | MW |
| `<variable>_change`, `<variable>_pct_change` | change from the previous calendar year of the same unit or facility (`yoy=`) | variable's unit, % |

- **Facility level** (`level=facility`): rows add up their units' reported
  values. `units_with_missing_values` counts the units that had a gap. Each
  indicator uses only the units that reported both of its inputs.
- **Year-over-year changes:** missing when the previous year has no record,
  and the percentage change is also missing when the previous value is 0.
  The previous year is loaded automatically even when a year filter
  leaves it out.
- **Capacity factor** is not calculated, because CAMPD annual data has no
  nameplate capacity.

The records in an analysis are chosen with the
[explorer's URL parameters](#search-reference): year range, state, facility,
unit, fuel, unit type, controls, program, and minimum operating time or gross
load. So `/api/analysis/indicators?state=KY&primary_fuel=coal&year_min=2018&yoy=co2_mass`
can always be re-run to get the same result.

### Analytical dataset builder

The **Analytical Dataset Builder** page (`/analysis`, in the sidebar under
*Phase 2: Analysis*) puts all of this in the browser. Choose records with the
filters above, then see:

- how many records, facilities, units, states and years are selected
- a missing-value summary for every variable, including how many indicator
  values are undefined because the denominator is 0
- the available variables with their definitions
- a preview of the indicators, with optional year-over-year change

The selection is part of the page address. **Save configuration** downloads it
as a JSON file, and **Load configuration** rebuilds the same dataset from that
file. **Download CSV** and **Excel** export every selected row. The Excel file
has an *about* sheet listing the filters, the counts, the rule for missing
values and the indicator definitions.

## Phase 2: statistics, comparisons and TRACI impacts

Week 2 adds three pages, linked by tabs to the dataset builder. All of them take
the builder's record filters, so a selection moves between them unchanged and
every result can be reproduced from its URL. Missing values are excluded and
counted, never treated as 0.

### Descriptive statistics (`/analysis/statistics`)

`app/services/statistics.py` describes every numeric variable (measurements,
derived indicators and TRACI impacts) at the unit-year or facility-year level:

| Statistic | Definition |
| --- | --- |
| count, missing | values present, values not reported or undefined |
| mean, std | average; **sample** standard deviation (n − 1) |
| min, Q1, median, Q3, max | quartiles by linear interpolation (numpy/pandas `linear`, Excel `PERCENTILE.INC`) |
| IQR | Q3 − Q1 |
| P5, P10, P90, P95 | percentiles, same method |
| SE, 95% CI | std / √n; mean ± t(0.975, n − 1) × SE (SciPy Student's t) |
| skewness | adjusted Fisher–Pearson coefficient (SciPy, `bias=False`) |
| outliers | values outside Q1 − 1.5 IQR … Q3 + 1.5 IQR (the box-plot rule) |

`group_by` (year, state, primary_fuel, unit_type; year or state for facilities)
gives the same statistics within each group.

### Comparisons and rankings (`/analysis/compare`)

Choose what to compare (`by`: state, primary_fuel, facility, unit_type, year) and
on what (`metric`: any variable or TRACI impact). Each group's value is:

- **totals** (mass, load, heat input, TRACI impacts): the sum of its unit-years;
- **rates** (intensities, heat rate, impact per MWh): its total numerator ÷ total
  denominator over unit-years that reported both, never the average of unit
  rates, which would let a small unit count as much as a large one;
- **operating time**: the average per unit-year.

Each group gets a rank (1 = highest; ties share the best rank), a percentile (share
of groups at or below it), a z-score, its share of the total (totals only) and its
absolute and percentage difference from a reference: a group you choose
(`baseline=OH`), or by default the average group (totals) or all selected records
combined (rates). A **Kruskal–Wallis H test** (SciPy) on the unit-year values says
whether the groups differ by more than chance, with the effect size ε² = H / (n − 1).
Groups with fewer than 5 values are marked *small sample*.

### TRACI assessment engine (`/analysis/impacts`)

`app/services/impacts.py` turns the selected CAMPD records into potential impacts:

1. filter the records (the builder's filters);
2. convert short tons to kilograms: `mass_kg = mass_short_tons × 907.18474`;
3. map each pollutant to its stored TRACI air-emission factor (exact names: CO₂ →
   CARBON DIOXIDE, SO₂ → SULFUR DIOXIDE, NOx → NITROGEN OXIDES);
4. `Impact_c = Σ_i mass_kg_i × CF_i,c` for each category c, kept separate:

   | Category (shown as) | Unit | Formula (TRACI 2.2) |
   | --- | --- | --- |
   | Acidification (acid rain) | kg SO₂ eq | SO₂ kg × 1 + NOx kg × 0.7 |
   | Global warming potential (climate change) | kg CO₂ eq | CO₂ kg × 1 |
   | Particulate matter formation (fine dust and soot) | kg PM2.5 eq | SO₂ kg × 0.0611 + NOx kg × 0.00722 |
   | Photochemical ozone formation (smog) | kg O₃ eq | NOx kg × 24.79 |

5. optionally divide by gross load for the impact per MWh.

A unit-year's impact in a category is calculated only when **every** pollutant
the category uses was reported. A unit with NOx but no reported SO₂ has no
acidification value, not an underestimate. The page says how many unit-years
each category left out. The page also shows the factors and version used, each
pollutant's share, a record worked through by hand, and totals ranked by state,
fuel, unit type, year or facility. `version=` picks a stored TRACI version
(latest by default). The CSV has one row per unit-year with the kg masses, every
impact and the TRACI version. The Excel file adds the totals, the groups, the
factors and an *about* sheet. These are potential impacts for comparing sources,
not measured harm.

## Phase 2: prediction, sensitivity and scenarios

A short technical summary, with results, is in [`docs/PHASE2_REPORT.md`](docs/PHASE2_REPORT.md); the full Phase 2 report is submitted separately.
In short (`app/services/prediction.py`):

- **Target:** a unit's annual CO₂ (short tons), a regression.
- **Features:** electricity generated, hours running, primary fuel, unit type, and SO₂/NOx/particulate controls.
- **Left out to prevent target leakage:** heat input (EPA calculates CO₂ from it for many units), SO₂/NOx, anything computed from CO₂, IDs and the year.
- **Chronological split:** the latest year with enough data tests, the year before validates, earlier years train. Thin years are set aside.
- **Models:** a mean baseline, ridge regression, a decision tree and a random forest, each in a scikit-learn pipeline (median imputation, scaling, one-hot encoding). The lowest validation RMSE wins. MAE, RMSE, R² and MAPE are reported for every model.
- **Saving:** the chosen pipeline is saved with joblib; its metadata (split, metrics, parameters, training ranges, library version) goes in the `model_runs` table.
- **Training:** press **Train the model** on `/prediction`, or run `flask model train`.
- **What to expect:** the scores depend on which years are loaded. With only the two files from
  [Reproducing the results](#reproducing-the-results) loaded, the split is train 2015, 2018 and 2019 (Kentucky),
  validate 2020, test 2024, and ridge regression wins (test R² 0.73). The report's results (random forest, test
  R² 0.960, MAE 45,737 tons) come from the team database: 25,832 records for 2015, 2016, 2018–2021 and 2025.
- **Choose the years:** on the *How good is the model?* tab, tick the training years and pick the validation and test
  years, then press **Train with these years** (the app refuses any choice that is not in time order). **Let the app
  choose** restores the automatic split.
- **Try it: predict one unit:** search or click a unit (or a dot on the predicted-vs-real chart), edit its inputs and
  press **Predict**. The page compares the prediction with the real value and explains why it is close or off: no
  electricity reported (industrial steam boilers), inputs outside the training range, rare fuels or unit types, few
  training units of that size and fuel, or an unusually efficient or inefficient unit.
- **Sensitivity:** holds a unit fixed and steps one input across and beyond its training range. The page shades the out-of-range zone.
- **Scenarios:** change electricity or hours by a percentage for one unit or the whole test year. The page reports (scenario − baseline) / baseline × 100 and warns about values outside the training data or past 8,784 hours.

| Endpoint | Returns |
| --- | --- |
| `GET /api/model` | the current model's record |
| `GET /api/model/predictions` | real and predicted CO₂ for every test-year unit |
| `GET /api/model/sensitivity?variable=&unit=&steps=` | one-variable-at-a-time curve |
| `GET /api/model/scenarios?unit=&gross_load=&operating_time=` | preset and custom scenarios |
| `GET /api/model/predict?unit=&gross_load=&operating_time=&primary_fuel=&unit_type=&has_*_control=` | predict one unit (real or typed inputs), with the real value, verdict and reasons it is close or off |
| `GET /api/model/units?q=` | search the test year's units |
| `GET /api/model/highlights?n=` | closest predictions and biggest misses, with their main reason |
| `GET /prediction/download?format=csv\|xlsx` | test-year predictions (Excel adds an *about* sheet) |
| `GET /prediction/scenarios/download` | scenario results with metadata |
| `GET /prediction/model.json` | the full reproducibility record |

## AI assistant

The **Ask AI** tab on the right of every page opens a chat panel. You can:

- **Ask about the data:** *"Top 10 CO₂ emitters in Ohio"*, *"Compare Ohio coal
  CO₂ across the years"*, *"What is the average heat rate of gas units in
  Texas?"*
- **Ask about your screen:** *"What filters am I using?"*, *"Explain this
  table"*, *"Which row has the highest CO₂ intensity here?"*
- **Ask about your setup:** *"What data and settings do I have?"*, *"Is any
  import waiting for review?"*
- **Ask it to take you somewhere or change the view:** *"Open the dataset
  builder for these units for 2019 to 2020"*, *"Sort this by NOx"*, *"Show me
  the Gavin plant"*, *"Give me a CSV of this"*

The conversation follows you from page to page, and **New chat** starts over.

**How it works** (`app/services/assistant.py`):

1. With each question the panel sends a snapshot of the page you are looking
   at: the address, heading, filters, form values, number cards and the first
   rows of each table. Password and hidden fields are never included.
2. Google's Gemini model reads the question, the snapshot and a guide to the
   site's pages, and calls these tools:

   | Tool | What it does |
   | --- | --- |
   | `query_epa_database` | Totals and rankings by facility, state, unit or year, and year-over-year changes, with real SQL |
   | `summarize_records` | Count, missing values, mean, median, standard deviation, quartiles, IQR, minimum and maximum of every measurement, derived indicator and TRACI impact, for any selection |
   | `compare_and_rank` | Ranks states, fuels, facilities, unit types or years on any variable, with absolute and percent differences from a reference and a Kruskal–Wallis test |
   | `assess_traci_impacts` | TRACI potential impacts (totals, per MWh, pollutant shares), optionally by group |
   | `get_app_status` | What data is loaded, recent imports, files waiting for review, which keys and services are set up (yes or no only), and the TRACI factors |
   | `navigate` | Opens a page with filters, or offers a download link. Only the site's own pages are allowed; deleting or posting forms is not. |

3. Gemini explains the results in plain English. It is told never to invent
   numbers. When it navigates, the page opens right after its answer.

**It cannot change data.** For retrieving data from the EPA, uploading or
approving a file, deleting a dataset, saving a key or loading shared data, it
opens the right page, pre-filled where possible, and tells you which button to
press. The Data Retrieval form accepts `?year=&state=&fuel_type=...`, so it can
be pre-filled.

For year comparisons, the tool itself calculates each year's absolute and
percentage change. The model only quotes them, because language models are
unreliable at arithmetic. Values that were blank in CAMPD are reported as
"not reported", not as 0, as in the rest of Phase 2.

**Setup on each computer:**

1. `pip install -r requirements.txt`. This installs `google-genai`.
2. Get a free key at <https://aistudio.google.com/apikey>.
3. Paste the key on **Settings → Gemini API key**. The app checks it with Google
   and saves it as `GEMINI_API_KEY` in `.env`.

Without the package or a key, the panel says how to set it up, and the rest of
the app is unaffected.

**Limits and privacy:**

- The free tier has a usage limit. When it is reached, the panel says so. You
  can then set `GEMINI_MODEL` in `.env` to another model.
- Questions, the page snapshot, and the database results used to answer them
  are sent to Google.
- An answer that needs several tool calls can take up to about half a minute.
- AI answers can contain mistakes. Check important numbers in the Data Explorer.

## Glossary

The people reading this data may not be scientists, so the app writes every
technical term followed by its everyday meaning, for example **Acidification
(acid rain)** or **Gross load (electricity generated, MWh)**. Narrow table
columns show the meaning on a small line under the heading. The wording comes
from one place, `app/glossary.py`, and the AI assistant uses the same glossary
when it explains results. CSV and Excel column names stay technical
(`co2_mass_short_tons`) so other software can read them. The Excel export's
*about* sheet gives each variable's everyday meaning.

| Term | Everyday meaning |
| --- | --- |
| CO₂ | carbon dioxide, the main gas behind global warming |
| SO₂ | sulfur dioxide, a gas that causes acid rain and harms breathing |
| NOx | nitrogen oxides, gases that cause smog and acid rain |
| Hg | mercury, a toxic metal |
| PM | particulate matter: fine dust and soot |
| Gross load | the electricity a unit generated |
| Heat input | the energy in the fuel a unit burned |
| Heat rate | fuel burned per MWh of electricity; lower means more efficient |
| Emission intensity | pollution per MWh of electricity generated |
| Operating utilization | the share of the year a unit was running |
| Unit | one generator (boiler or turbine) at a power plant |
| Facility | a power plant, which can have several units |
| MWh | megawatt-hour, 1,000 kilowatt-hours of electricity |
| MMBtu | million British thermal units, a measure of heat energy |
| Short ton | 2,000 pounds (907 kg) |
| Year-over-year change | the change from the year before |
| Global warming potential | climate change |
| Acidification | acid rain |
| Particulate matter formation | fine dust and soot that harm breathing |
| Photochemical ozone formation | smog |
| Ozone depletion | thinning of the ozone layer |
| Characterization factor | how strongly 1 kg of a pollutant adds to an impact |
| CO₂-eq, SO₂-eq, O₃-eq, PM2.5-eq | 'equivalent': the amount of the reference pollutant that would have the same effect |
| Potential impact | a comparison of possible harm, not measured damage to people or places |

## JSON API

All responses are JSON, including errors (`{"error": ..., "detail": ...}`).

| Endpoint | Description |
| --- | --- |
| `GET /api/emissions/records` | Explorer search as JSON; accepts every [search parameter](#search-reference); `400` lists invalid parameters |
| `GET /api/emissions/top-facilities?year=&limit=` | Facilities ranked by total CO₂ for one year (latest by default) |
| `GET /api/emissions/years` | Reporting years with data, newest first |
| `GET /api/analysis/summary` | For the selected records (explorer filters + `level`): counts of records, facilities, units, states and years; a missing-value summary per variable; and the variables available |
| `GET /api/analysis/indicators` | Derived indicators for the selected records, with `level`, `yoy`, `sort`, `order`, `page`, `per_page` (≤ 1,000); missing values are `null`; includes indicator definitions |
| `POST /api/ai/query` | AI assistant: `{"prompt": ..., "history": [...], "page": {...}}` → `{"response": ..., "actions": [...]}` (needs a Gemini key) |
| `GET /api/traci/factors?version=` | Stored TRACI factors (latest version by default) |
| `GET /api/analysis/statistics` | Descriptive statistics (explorer filters + `level`, `variables`, `group_by`) |
| `GET /api/analysis/compare` | Group comparison and ranking (explorer filters + `by`, `metric`, `baseline`, `order`, `limit`), with the Kruskal–Wallis test |
| `GET /api/viz/{timeseries,bar,distribution,scatter,correlation,map,traci}` | Data for the visualization dashboard (filters `state`, `fuel`, `year_min`, `year_max`, `year`; chart options `metric`, `group`, `by`, `limit`, `x`, `y`); same missing-value rule and TRACI factors as the analysis pages |
| `GET /api/traci/impacts` | TRACI impact assessment (explorer filters + `version`, `group_by`, `metric`, `limit`): totals, per MWh, pollutant shares, groups, a worked example |
| `GET /api/emissions/interpret?q=` | Reads a plain-English description as search parameters; returns the parameters, how each phrase was read, unused words, and `explorer_url` / `records_url` for the same search |

See `CONNECT.md` for response shapes and front-end integration notes.

## Running the tests

```bash
pytest
```

The suite (252 tests) runs against an in-memory SQLite database and a temporary
upload folder, and mocks the CAMPD API, so it needs no network or `.env`. It
covers every validation rule, ingestion and re-import, database constraints,
the search builder (filters, ranges, top-N, facility totals, group-and-rank,
history), description-based search, missing-value flags, derived indicators and
year-over-year changes, the analytical dataset builder and its downloads,
descriptive statistics, comparisons, rankings and the Kruskal–Wallis test, the
TRACI impact calculation (checked by hand), the TRACI workbook reader and seed migration, the AI assistant's tools, navigation safety and
error handling (with a fake Gemini client, so no key is needed), the upload → review → approve/cancel
flow, retrieval, the API-key settings, a push/pull round trip through a shared
database, every page, and every download.

## Project structure

```
epaData/
├── app/
│   ├── __init__.py          # app factory, SQLite foreign keys, blueprints
│   ├── models.py            # SQLAlchemy models (8 tables)
│   ├── glossary.py          # everyday meanings of technical terms
│   ├── cli.py               # flask campd ..., flask data ..., flask traci ...
│   ├── templating.py        # Jinja filters and URL helpers
│   ├── routes/
│   │   ├── main.py          # dashboard, explorer, compare, detail, data sources, coverage
│   │   ├── retrieval.py     # CAMPD retrieval page
│   │   ├── upload.py        # upload, review, approve, cancel
│   │   ├── download.py      # downloads page and CSV/Excel exports
│   │   ├── settings.py      # CAMPD and Gemini API keys, shared-data settings
│   │   ├── analysis.py      # dataset builder, statistics, compare, TRACI impacts, downloads
│   │   └── api.py           # JSON endpoints, including the AI assistant
│   ├── services/
│   │   ├── validation.py    # reading, column mapping, validation rules
│   │   ├── ingest.py        # staging, import, provenance, enrichment
│   │   ├── campd.py         # CAMPD API client
│   │   ├── search.py        # explorer query builder
│   │   ├── describe.py      # description-based search (plain English -> filters)
│   │   ├── analysis.py      # analytical data layer: missing values, indicators, YoY
│   │   ├── statistics.py    # descriptive statistics, comparisons, rankings (pandas/SciPy)
│   │   ├── impacts.py       # TRACI assessment engine: kg, factors, impacts, per MWh
│   │   ├── visuals.py       # data for the Plotly visualization dashboard
│   │   ├── prediction.py    # CO2 model: split, training, metrics, sensitivity, scenarios
│   │   ├── assistant.py     # AI assistant: Gemini plus the database tool it calls
│   │   ├── traci.py         # EPA TRACI factor import
│   │   ├── shared.py        # push to / pull from the shared database
│   │   └── exports.py       # CSV / Excel responses
│   ├── templates/           # Jinja templates (Bootstrap 5)
│   └── static/              # CSS, JavaScript (Chart.js charts)
├── data/                    # epadata.db and uploads/ (git-ignored)
├── migrations/              # Alembic migrations
├── sample_data/             # CAMPD extracts and a validation demo file for trying the app
├── tests/                   # pytest suite
├── sync_campd.py            # legacy wrapper for `flask campd fetch`
├── requirements.txt
└── run.py
```

## Deploying online (Render)

The app keeps its data in a SQLite file, so it needs a host that runs it as one
ordinary server. Serverless hosts such as Vercel wipe files between requests
and are not suitable. `render.yaml` and `render_start.sh` deploy it on
[Render](https://render.com)'s free plan:

1. In Render, choose **New > Blueprint** and connect this GitHub repository.
2. Enter `SHARED_DATABASE_URL` (the team's Supabase connection string) and,
   optionally, `CAMPD_API_KEY` and `GEMINI_API_KEY`. Render creates `SECRET_KEY`.
3. Deploy. Each time the server starts, `render_start.sh` creates the
   database, copies the shared data into it (`flask data pull-shared`), trains
   the model (`flask model train`) and starts gunicorn. This takes about a minute.

A free instance sleeps after 15 minutes without visits and starts again from
the shared data on the next visit, so uploads and models made online do not
last past a restart. The deployed app uses all of the shared data, so its
counts and model results can differ from the report's.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Could not locate a Flask application` | `.env` is missing or lacks `FLASK_APP=run.py`. |
| `no such table: ...` | Run `flask db upgrade`. |
| `Can't locate revision identified by ...` | Pull the latest `migrations/versions/`, then `flask db upgrade`. |
| Retrieval page asks for an API key | Paste your key into the box on that page (or set `CAMPD_API_KEY` in `.env`). |
| "The EPA rejected that key" | Copy the whole key from the EPA's email; it is 40 letters and digits. |
| "already has data, so shared data was not loaded" | Stop the app, delete `data/epadata.db`, start it again, and load. |
| Could not load the shared data | Check `SHARED_DATABASE_URL` (password percent-encoded if it has `@ : / ? #`). |
| `CAMPD API returned HTTP 429` | Rate limit; wait a minute and retry. |
| `CAMPD API returned HTTP 403` | The API key is wrong or inactive. |
| Upload says "larger than the upload limit" | Raise `MAX_UPLOAD_MB`, or split the file. |
| `ModuleNotFoundError` | Activate the virtual environment and `pip install -r requirements.txt`. |
| Charts don't appear | They load Chart.js from a CDN; check the browser's network connection. |

## Data sources and attribution

- U.S. EPA Clean Air Markets Program Data: <https://campd.epa.gov/>
  (API: <https://www.epa.gov/power-sector/cam-api-portal>)
- U.S. EPA TRACI 2.2 characterization factors: <https://www.epa.gov/chemical-research/tool-reduction-and-assessment-chemicals-and-other-environmental-impacts-traci>
- Not used yet: eGRID, NEI, WebFIRE / AP-42.
