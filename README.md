# Software Acquisition Decision Lab

A local application for exploring **build-versus-buy cost scenarios** using real BLS wage benchmarks and published software prices. Change development effort, recurring support, workload, billing, and growth assumptions; inspect annual cost components and see how the comparison changes.

The business use is acquisition planning: make the assumptions behind an estimate visible, compare consistent cost categories, and identify what still needs a vendor quote or pilot. The app is a **stateless scenario workbench** with no transaction database, purchasing action, or account requirement. Calculated costs are estimates, not observed project spending or proven savings.

**Python 3.11+ · Flask · Decimal arithmetic · offline bundled data.** Running this project does not require buying any of the software being compared.

## What the app does

- Compares custom development with two documented subscription alternatives across one to ten full years.
- Separates one-time implementation from recurring labor, hosting/integration, and subscription costs.
- Applies documented user limits and appointment pricing tiers; missing prices or insufficient captured capacity leave an option unavailable.
- Shows cumulative costs and a six-point sensitivity analysis that changes only one-time developer hours.
- Exports scenario inputs and results as JSON, and annual cost components as CSV.
- Provides a searchable real wage catalogue, source provenance, and calculation-method pages.

The application does not retain submitted scenarios. Save a JSON export to keep a calculation's inputs, source identities, and results.

## Real inputs and modeled outputs

| Input source | Bundled evidence |
|---|---|
| BLS May 2025 national OEWS estimates | 830 detailed occupation estimates; 772 published hourly medians and 58 unavailable medians |
| Zoho FSM Professional | 29 published appointment allowances, with monthly and annual prices |
| Housecall Pro Essentials | Five-user standard monthly and annual-billing alternatives |
| Editable scenario | Hours, implementation costs, overhead, maintenance, support, hosting, and growth assumptions |

The wage catalogue contains occupation estimates, not individual worker records. Only the four explicitly mapped role medians enter the cost model. Missing hourly wages stay missing. The two software plans provide **30 capacity rows and 60 price observations**, checked on December 6, 2026. Jobber is excluded because its team and billing combinations were not reconciled into a verified five-user quote for this snapshot.

The default five-year scenario uses five users, 200 monthly billable appointment units, and annual billing:

| Alternative | Modeled year-one cost | Modeled five-year cost |
|---|---:|---:|
| Custom build | $110,342.68 | $170,697.64 |
| Zoho FSM Professional | $8,442.06 | $20,747.64 |
| Housecall Pro Essentials | $8,790.06 | $22,595.22 |

These results depend on the supplied assumptions and do not establish equivalent functionality or recommend a purchase. Both buy alternatives include modeled implementation and recurring administration costs. Custom maintenance and support begin in year one. See [RESULTS.md](RESULTS.md) for the full comparison and [DESIGN.md](DESIGN.md) for formulas, rounding, and trade-offs.

## Run locally

Download the **whole repository** with GitHub's **Code → Download ZIP**, extract it, and open a terminal in that folder. Or clone it:

```bash
git clone https://github.com/DrWilliams1/software-acquisition-decision-lab.git
cd software-acquisition-decision-lab
```

Keep the Python files, `scenario.json`, `data/`, `templates/`, and `static/` together. The notebook alone is not a self-contained project.

Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

macOS or Linux:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python app.py
```

Open **http://127.0.0.1:5000**. Stop the server with **Ctrl+C**. The app binds only to the local loopback interface, with debugging disabled. After dependency installation, the baseline app and checks require no network access, API key, subscription, GPU, or Databricks workspace.

This is a runnable local app, not a hosted website. The recorded environment used **Python 3.12.16 and Flask 3.1.3 on Linux**. Windows and macOS commands are provided; those operating systems were not separately tested.

## Verify and reproduce

Run from the repository root. In these commands, `python` means the virtual-environment interpreter used above.

```bash
python prepare_wages.py
python verify.py
python -m unittest discover -s tests -v
python analyze.py --output .local/reproduced-analysis.json
```

`prepare_wages.py` reparses the retained official workbook and reconstructs the wage CSV byte-for-byte. `verify.py` validates the published manifest and recorded evidence; it does not rerun the test suite. The last two commands rerun tests and recompute the scenario evidence without replacing the committed baseline result.

Recorded validation: **50 passing tests** (34 core and 16 in-process Flask HTTP tests), **24 passing analysis checks**, and **7 executed notebook code cells**. See [test evidence](results/test_report.json) and [analysis evidence](results/analysis.json). No browser UI automation, vendor pilot, or live-hosting validation is claimed.

The [executed walkthrough](notebooks/Software_Acquisition_Walkthrough.ipynb) explains source data, assumptions, cost components, billing, and sensitivity. GitHub can display its saved outputs. Optional notebook setup within the same environment:

```bash
python -m pip install notebook ipykernel
python -m notebook
```

Use that environment as the notebook kernel. Runtime dependencies are pinned in [requirements.txt](requirements.txt); optional notebook dependencies are not fully pinned. Saved outputs were produced through sequential in-process IPython execution from both supported launch directories, rather than a browser-driven Jupyter session.

## Data and interpretation

- **Wages:** [BLS OEWS tables](https://www.bls.gov/oes/tables.htm), with the exact May 2025 archive, transformation rules, and limitations documented in [data/WAGES.md](data/WAGES.md).
- **Prices:** Dated factual observations from vendor-owned pages, with billing conversions and exclusions documented in [data/PRICES.md](data/PRICES.md).
- **Scenario:** Every editable baseline assumption is recorded in [scenario.json](scenario.json).

The workload input represents **billable appointment units**, which can exceed job count for a multi-date Zoho service. The calculator chooses the smallest sufficient published tier. Housecall Pro has no appointment tier modeled here; this does not certify unlimited capacity. Annual prices are full-year amounts; monthly billing contributes twelve payments per year. Industry-specific terms, taxes, promotions, add-ons, financing, downtime, and exit costs are outside this model.

BLS employee wages are not contractor billing rates or current hiring quotes. Growth percentages are assumptions, not forecasts. The model does not score feature fit, validate implementation feasibility, or measure ROI. Those decisions require evidence beyond an advertised price and a cost calculation.

To capture the same wage release again into a separate empty directory:

```bash
python prepare_wages.py --download --output refreshed_wages
python prepare_wages.py --source-dir refreshed_wages
```

This does not overwrite or switch the app's baseline. Vendor prices require a new source review before updating their dated facts and provenance.

Project code is licensed under [MIT](LICENSE), copyright **2026 Joe B. Williams**. BLS numerical source data are attributed public-domain material; vendor materials and trademarks retain their respective rights. The code license does not relicense commercial webpages.
