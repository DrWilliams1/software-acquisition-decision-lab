# Real wage benchmarks

The wage data are the **U.S. Bureau of Labor Statistics (BLS), May 2025 national Occupational Employment and Wage Statistics (OEWS) estimates**. The project retains the exact [official ZIP](bls_oesm25nat.zip) and a normalized [CSV](wages.csv). The data were captured on **December 6, 2026 at 21:41:03 UTC**. The reference period remains **May 2025**.

Source download: <https://www.bls.gov/oes/special-requests/oesm25nat.zip>, linked from the [official OEWS tables page](https://www.bls.gov/oes/tables.htm). The [provenance receipt](wage_provenance.json) records source and derived-file hashes, byte counts, scope, transformations, and missingness.

## Scope and selection

The official workbook contains **1,401 occupation-level rows**: one total, 22 major groups, 94 minor groups, 454 broad groups, and **830 rows marked `O_GROUP = detailed`**. The CSV retains every detailed row, sorted by occupation code. It contains national, cross-industry estimates across the workbook's combined private and government ownership scope (`AREA = 99`, `AREA_TYPE = 1`, `NAICS = 000000`, `OWN_CODE = 1235`).

BLS uses “detailed” for the most detailed estimate available; this can include an OEWS-specific combination or a broader occupation when more detailed estimates are unavailable. This is a dataset of published occupation estimates, not 830 individual worker records.

**772 occupations have a published hourly median. The other 58 contain `*`, meaning the hourly wage estimate is unavailable.** Some occupations have only annual wages. Those hourly values remain blank in the CSV. The pipeline never replaces them with zero or divides an annual wage by 2,080 to invent an hourly figure. In this captured subset, each of the four retained hourly percentile columns also has 58 unavailable observations; all 830 employment estimates are present.

The four role mappings used by the cost model are:

| Model role | Occupation code | BLS occupation title | Median hourly wage (USD) |
|---|---|---|---:|
| Analyst | 15-1211 | Computer Systems Analysts | 50.89 |
| Developer | 15-1252 | Software Developers | 65.38 |
| Tester | 15-1253 | Software Quality Assurance Analysts and Testers | 50.14 |
| Support | 15-1232 | Computer User Support Specialists | 29.74 |

All 830 detailed rows are available for benchmark inspection. Only the four explicitly mapped medians enter the current calculation model. Project hours, overhead, maintenance effort, migration expenses, and growth percentages are separate editable assumptions, not BLS observations.

## Transformations and retained evidence

`prepare_wages.py` reads the named worksheet `national_M2025_dl` inside `oesm25nat/national_M2025_dl.xlsx` from the retained ZIP. It resolves the worksheet through the XLSX relationships and reads literal values using Python's standard-library ZIP and XML modules. It does not execute formulas or require Excel, pandas, or openpyxl.

The pipeline preserves source occupation codes and titles. Numeric hourly amounts are represented as decimal strings with two places. Some XLSX cells serialize two-decimal values with tiny floating-point tails, such as `64.260000000000005`; the parser accepts only discrepancies below one billionth of a dollar when formatting to cents. Larger unexpected precision fails verification.

| CSV field | Original source field or fixed metadata |
|---|---|
| `occupation_code` | `OCC_CODE` |
| `occupation_title` | `OCC_TITLE` |
| `median_hourly` | `H_MEDIAN` |
| `hourly_p10`, `hourly_p25`, `hourly_p75`, `hourly_p90` | `H_PCT10`, `H_PCT25`, `H_PCT75`, `H_PCT90` |
| `employment` | `TOT_EMP`, a BLS estimate rounded to the nearest 10 |
| `reference_period` | `2025-05`, the named source release |
| `geography` | United States, national cross-industry scope |
| `source_url` | Exact official ZIP download URL |

The original archive preserves every source field, unavailable-value marker, worksheet, and field note. The normalized CSV contains only the fields needed by this project. No observation is sampled, simulated, or replaced with an invented wage.

## Verify or download

From the repository root, verify the fixed baseline without network access:

```bash
python prepare_wages.py
```

This checks both files against their hashes and byte counts, reparses the retained ZIP, rebuilds the CSV byte-for-byte, verifies unique occupation codes, confirms all four role medians are available, and reconciles the recorded counts and missing-value markers.

An explicit refresh captures the same May 2025 release into a separate empty directory:

```bash
python prepare_wages.py --download --output refreshed_wages
python prepare_wages.py --source-dir refreshed_wages
```

The downloader refuses to replace a nonempty destination. It does not switch the app to a new snapshot or overwrite the committed data. Historical source files may be revised; a new capture has its own receipt. No API key, account, or paid service is required.

## Interpretation and reuse

The [BLS technical notes](https://www.bls.gov/oes/2025/may/oes_tec.htm) describe survey scope, estimation, and wage definitions. These occupation estimates provide a reproducible wage benchmark; they are not contractor bill rates, actual project invoices, or current recruiting quotes. National medians do not represent a particular location, industry, skill mix, seniority, or team. OEWS excludes self-employed workers and includes both full- and part-time wage and salary employment within its survey scope.

OEWS wages exclude employer supplementary benefits and certain premium payments. The app's overhead percentage is therefore a separately stated assumption, not a benefits estimate supplied by this dataset. The May 2025 wage reference and any scenario growth assumptions remain distinct. Wage percentiles describe the wage distribution, not confidence bounds on a project-cost forecast.

The [BLS copyright statement](https://www.bls.gov/opub/copyright-information.htm) places its published material in the public domain except for previously copyrighted photographs and illustrations, and requests source attribution. This project attributes the numerical data to BLS and does not reuse its emblem or imply endorsement. The repository's software license covers the project code separately.
