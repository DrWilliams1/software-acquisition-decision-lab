# Recorded scenario results

The [analysis report](results/analysis.json) combines actual published wage and price observations with the editable [baseline scenario](scenario.json). **The outputs are calculated estimates, not empirical project costs, realized savings, or verified vendor suitability.** All amounts below are nominal USD, undiscounted, over full years.

## Observed inputs

The BLS May 2025 national workbook yields **830 detailed occupation estimates**. Of these, **772** have published hourly medians and **58** do not. Missing values remain blank. Four role medians enter the cost model:

| Role | Occupation code | Median hourly wage |
|---|---|---:|
| Systems analyst | 15-1211 | $50.89 |
| Software developer | 15-1252 | $65.38 |
| Software QA analyst/tester | 15-1253 | $50.14 |
| User support specialist | 15-1232 | $29.74 |

The price snapshot contains two plans, 30 capacity rows, and 60 monthly/annual observations. At 200 monthly billable appointment units, Zoho FSM Professional contributes **$1,440** per year under the annual option. Housecall Pro Essentials contributes **$1,788**, the annual cost of its advertised $149/month annual-billing equivalent. The scenario's five users fit the captured caps of 200 and five respectively. Price eligibility is not a test of operational fit.

## Baseline assumptions

The horizon is five years, with five users and constant monthly volume of 200 billable appointment units. The selected billing option is annual. One-time build effort is 120 analyst hours, 600 developer hours, 180 testing hours, and 100 support hours. Employer overhead is assumed at 30%; build contingency is 10%. Tools and migration allowances are $5,000 and $8,000.

Build recurring costs include $2,000 annual hosting, 120 developer maintenance hours, and 48 support hours. Buying includes 40 analyst setup hours, 24 support training hours, $2,000 upfront migration, 24 annual support-equivalent administration hours, and $500 annual integration cost. Assumed annual escalation from year two is 3% for labor, 3% for subscriptions, and 2% for other recurring costs.

These are planning inputs. The data sources do not establish that this effort delivers equivalent features across alternatives.

## Baseline results

| Alternative | One-time upfront | Year-one recurring | Year-one total | Five-year total |
|---|---:|---:|---:|---:|
| Custom build | $96,287.62 | $14,055.06 | $110,342.68 | $170,697.64 |
| Zoho FSM Professional | $5,574.17 | $2,867.89 | $8,442.06 | $20,747.64 |
| Housecall Pro Essentials | $5,574.17 | $3,215.89 | $8,790.06 | $22,595.22 |

The custom upfront amount includes loaded labor, tools, migration, and contingency. It appears once. Maintenance and support are added from year one, so the $96,287.62 upfront figure is not the complete first-year cost. Buying also includes implementation and ongoing work rather than comparing a complete build estimate with subscription fees alone.

Zoho has the lowest modeled amount in this particular scenario. The cost ordering does not establish that it satisfies requirements, that the custom build is feasible, or that any difference would become realized savings.

## Billing and growth comparisons

The billing comparison changes only the subscription billing option. The growth comparison sets all three escalation assumptions to zero.

| Alternative | Baseline five-year total | Monthly-billing five-year total | Zero-growth five-year total |
|---|---:|---:|---:|
| Custom build | $170,697.64 | $170,697.64 | $166,562.92 |
| Zoho FSM Professional | $20,747.64 | $22,658.93 | $19,913.62 |
| Housecall Pro Essentials | $22,595.22 | $25,143.59 | $21,653.62 |

At the captured tier, monthly billing uses $150 × 12 for Zoho and $189 × 12 for Housecall Pro in year one. Annual amounts are already full-year costs and are not multiplied by twelve again. Custom-build costs are unchanged by subscription billing. With zero escalation, each total reconciles to upfront cost plus five times first-year recurring cost.

## Development-effort sensitivity

Only the one-time developer-hour assumption varies. Maintenance, support, and buy-side assumptions stay fixed.

| Developer hours | Baseline multiplier | Modeled five-year custom cost |
|---|---:|---:|
| 300 | 0.50 | $142,649.62 |
| 450 | 0.75 | $156,673.63 |
| 600 | 1.00 | $170,697.64 |
| 750 | 1.25 | $184,721.65 |
| 900 | 1.50 | $198,745.66 |
| 1,200 | 2.00 | $226,793.68 |

Both subscription totals remain unchanged across this sweep. The range shows how this implementation responds to an input; it is not a confidence interval, probability distribution, or estimate of likely delivery effort. No cost crossover appears in this chosen range.

## Validation evidence

| Check | Recorded outcome | Scope |
|---|---|---|
| Core behavior tests | 34 passed | Exact arithmetic, rounding, inputs, source integrity, capacity, missing prices, billing, growth, and sensitivity |
| HTTP behavior tests | 16 passed | In-process Flask pages, submitted scenarios, exports, validation, escaping, and request boundaries |
| Analysis checks | 24 passed, zero failed | Official wage reconstruction, source reconciliation, independent annual components, zero-growth totals, billing, and sensitivity |
| Notebook execution | Seven cells completed without errors | Sequential in-process IPython, checked from repository root and `notebooks/` |

The recorded environment was Python 3.12.16 with Flask 3.1.3 on Linux. [Test evidence](results/test_report.json) identifies the tests and source hashes. The [analysis report](results/analysis.json) records each reconciliation check. The [notebook](notebooks/Software_Acquisition_Walkthrough.ipynb) retains actual outputs.

Tests use isolated fixtures to verify behaviors; the published baseline calculation uses real bundled source observations. Browser UI automation, a vendor pilot, and measurements of business benefit were not performed. Passing calculations verifies the stated model, not the accuracy of its workload or delivery assumptions.

The practical result is a repeatable acquisition-cost comparison whose observations, estimates, formulas, and unknowns can be inspected. See [DESIGN.md](DESIGN.md) for model boundaries and [README.md](README.md#verify-and-reproduce) for reproduction commands.
