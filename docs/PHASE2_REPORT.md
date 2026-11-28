# epaData Phase 2 report: analysis, prediction and scenarios

CS396 · Nb Bakari and Clement Anzuruni · due 29 November 2026

All numbers are from the project database on 22 November 2026: 25,832 unit-year
records from EPA's Clean Air Markets Program Data (CAMPD), reporting years 2015,
2016, 2018, 2019, 2020, 2021 and 2025. Every result can be reproduced from its
page address or from the metadata saved with each download.

## 1. What Phase 2 adds

| Week | Module | Page |
| --- | --- | --- |
| 1 | Analytical data layer: missing values restored, derived indicators (CO₂/SO₂/NOx per MWh, heat rate, utilization), year-over-year change, EPA TRACI 2.2 factors | `/analysis` |
| 2 | Descriptive statistics, group comparisons with rankings and a Kruskal–Wallis test, TRACI impact assessment | `/analysis/statistics`, `/analysis/compare`, `/analysis/impacts` |
| 3 | Interactive Plotly dashboard: trends, rankings, distributions, scatter and correlation heat map, facility map, TRACI by year | `/visualizations` |
| 4 | Prediction: CO₂ regression with a chronological split, a baseline and three scikit-learn models | `/prediction` |
| 5 | Sensitivity (one variable at a time) and scenario analysis with out-of-range warnings | `/prediction` |
| 6 | Exports with metadata, end-to-end tests, this report, the demonstration | all pages |

## 2. Tools

| Tool | Used for |
| --- | --- |
| Flask, Jinja, Bootstrap | the web application and pages |
| SQLAlchemy, Alembic, SQLite | the database, its schema and migrations (`model_runs` stores trained models) |
| pandas, NumPy | loading records, missing values, indicators, aggregation |
| SciPy | confidence intervals, skewness, the Kruskal–Wallis test |
| scikit-learn | the prediction pipeline: imputation, scaling, one-hot encoding, models, metrics, permutation importance |
| joblib | saving and reloading the trained model |
| Plotly.js | interactive charts with tooltips and PNG/CSV export |
| pytest | 262 automated tests |

## 3. Prediction model (week 4)

**Target.** A unit's CO₂ emissions in a reporting year, in short tons
(regression). Unit-years without reported CO₂ are left out, never counted as 0.

**Features.** Electricity generated (gross load, MWh), hours running, primary fuel,
unit type, and whether the unit has SO₂, NOx or particulate control equipment.
Missing numbers are filled with the training-year median inside the pipeline.

**Target leakage prevented.** A feature must be known before the emissions are
counted and must not be computed from them:

| Left out | Why |
| --- | --- |
| Heat input | For many gas- and oil-fired units EPA *calculates* CO₂ from heat input × a fuel factor (40 CFR Part 75, appendix G). We tested it: with heat input, the random forest scored R² = 0.996 on 2025 but relied on heat input alone, and a "+10% electricity" scenario changed CO₂ by 0%. That is the answer in disguise. |
| SO₂ and NOx mass | measured at the same time as CO₂: other outcomes, not causes |
| CO₂ per MWh, heat rate, TRACI impacts | calculated from CO₂ or heat input |
| Facility and unit IDs | the model would memorise plants |
| Reporting year | the test year lies after all training years |

**Chronological split.** Years with at least a quarter of a typical year's records
are ordered. The latest is the test year, the one before validates, and all
earlier years train:

| Part | Years | Records |
| --- | --- | --- |
| Train | 2015, 2016, 2018, 2019 | 14,312 |
| Validation | 2020 | 3,412 |
| Test | 2025 | 3,468 |
| Set aside | 2021 (only 58 records) | – |

**Models and results** (test year 2025, never seen during training or selection):

| Model | MAE (tons) | RMSE (tons) | R² | MAPE* |
| --- | ---: | ---: | ---: | ---: |
| Baseline: training average | 547,463 | 853,525 | −0.005 | 3,762% |
| Ridge regression | 150,431 | 272,035 | 0.898 | 209% |
| Decision tree (depth ≤ 10) | 51,015 | 179,866 | 0.955 | 19% |
| **Random forest (120 trees), chosen** | **45,737** | **169,419** | **0.960** | **14%** |

\*MAPE over units emitting at least 1,000 tons; it explodes for tiny units.

The random forest had the lowest validation RMSE (2020), so it was chosen before
the test year was looked at. It cuts the typical error by 92% compared with the
baseline. 87% of units emitting at least 1,000 tons are predicted within 25%. By
permutation importance it relies most on electricity generated, then on having
particulate controls (which in practice marks coal units).

## 4. Sensitivity and scenarios (week 5)

**One variable at a time.** A baseline unit is held fixed while one input steps
from 20% below to 20% above its training range. The chart shades the region
outside the training data. There the forest's prediction goes flat, because tree
models cannot extrapolate, which is why the page warns.

**Scenarios** for all 3,468 units in 2025. The baseline prediction is 1.67 billion
tons against a real 1.64 billion. Percent change = (scenario − baseline) / baseline × 100.

| Scenario | Change in predicted CO₂ |
| --- | ---: |
| Increase gross load by 10% | +10.6% |
| Reduce gross load by 5% | −5.0% |
| Run 10% fewer hours | −1.1% |

Users can enter their own percentages, for the fleet or for one unit. Any unit
pushed outside the training range, or past 8,784 hours a year, is listed in a
warning and drawn in red.

**One unit at a time, and why.** The *Try it* tab predicts any 2025 unit, or a unit with typed inputs, and
explains the result by comparing the unit with the training years. Of the 2,778 units emitting at least 10,000
tons in 2025, 66% are predicted within 10% and 90% within 25%. The large misses have clear causes:

| Cause | Example (2025) | Miss |
| --- | --- | ---: |
| No electricity reported (an industrial boiler making steam); the model fills in a typical size | Manitowoc (WI) unit 8 | +614% |
| Few training units of that size burn that fuel, so the answer is pulled toward coal units | Charles R Lowman (AL) unit CC1, a 4.4 million MWh gas combined cycle | +173% |
| An unusually efficient or inefficient unit; the inputs do not describe efficiency | units far from their fuel's typical tons per MWh | varies |
| A rare fuel or unit type, or inputs outside the training range | petroleum coke, coal refuse | varies |

37% of the units missed by more than half reported no electricity. Adding steam output as a feature is
the clearest next improvement.

**Choosing the years.** The split can also be chosen on the page; the app refuses any choice that is not in
time order. Training on 2015–2016 and testing on 2019 gives R² 0.987; testing on 2025 gives 0.960. The
further the test year is from the training years, the larger the error, as expected for forecasting.

## 5. Exports and reproducibility (week 6)

| Export | Metadata included |
| --- | --- |
| Filtered dataset (`/analysis/download`) | filters, counts, indicator definitions, missing-value rule |
| Statistics, comparisons, TRACI impacts | filters, methods, TRACI version and factors, test results |
| Chart data (Data button on every chart) | `#` lines: chart, date, page address with filters, notes, model |
| Model predictions and scenarios (`/prediction/...`) | date, target, features, excluded features and why, split years, model parameters, every model's metrics, library version, model file |
| Model record (`/prediction/model.json`) | the full record above, as JSON |

## 6. Testing (week 6)

262 automated tests pass (`python -m pytest`). The prediction tests run the whole
module end to end on a synthetic dataset where the right answers are known:
- the split is chronological and sets aside a thin year;
- no feature leaks the target;
- the baseline predicts the training mean;
- metrics match hand calculations;
- the saved model reloads with identical predictions;
- sensitivity marks out-of-range steps;
- scenario percentages follow the formula, and warnings fire for impossible inputs;
- years chosen by hand must be in time order; one-unit predictions compare with the real value, treat edited inputs as a what-if, and explain missing electricity;
- the downloads carry their metadata, and the training command and migration work.

Every page was also checked in a browser on the real data.

## 7. Assumptions and limitations

- **Missing data.** Several years are missing or nearly empty (2017, 2021 to 2024),
  and Kentucky's records were removed for the Phase 1 demonstration. Totals by year
  reflect what is loaded, and the dashboard flags thin years.
- **Potential, not actual, impacts.** TRACI results compare emission sources; they
  do not measure harm.
- **Statistical test.** One unit appears in several years, so across years the
  Kruskal–Wallis p-values are a guide rather than proof.
- **What the model is.** It describes how CO₂ relates to activity, fuel and
  equipment in the training years. It is not a causal model. Changing electricity
  alone, with everything else fixed, is a simplification.
- **Extrapolation.** Predictions outside the training ranges are not reliable;
  random forests stay flat beyond the data.
- **Small units.** The model is less accurate in percentage terms for small
  units, which is why MAPE excludes units under 1,000 tons.
- **Single test year.** 2025 is one year. More recent years would strengthen the
  evaluation.
