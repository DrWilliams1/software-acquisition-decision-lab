# Acquisition decisions as reproducible scenarios

The application addresses a planning question: how do development effort, recurring work, subscription commitment, and workload change a software cost comparison? The deliverable is a stateless calculation workbench. It produces a traceable estimate from a complete set of inputs, with no account, purchasing action, or external service required at runtime.

The design applies development-strategy and acquisition concepts using real published wage and price observations, explicit planning assumptions, and deterministic arithmetic. Conceptual background: Tilley, *Systems Analysis and Design*, 13th edition (2025), Chapter 10.

## Keep observations and assumptions distinguishable

| Kind of input | Meaning in this project |
|---|---|
| BLS occupation wage observation | A published national employee-wage benchmark for a stated reference period |
| Vendor price observation | A published price for a stated plan, billing commitment, and modeled capacity |
| Development and implementation hours | Editable estimates of work; not an observed delivery record |
| Overhead, hosting, integration, maintenance, and support | Editable allowances; not vendor quotations |
| Annual escalation percentages | Assumed changes from year two onward; not forecasts |
| Calculated cost | A model result conditional on all of those inputs |

The benchmark catalogue preserves occupations whose hourly medians are missing or suppressed. A missing median is not zero, and the calculator requires published positive medians for its four selected roles. BLS wages exclude the separately modeled employer overhead; they are not external developer billing rates. The benchmark reference date does not become the date of a current hiring quote.

Price records preserve monthly and annual amounts separately. Annual amounts are full-year subscription commitments. They are not multiplied by twelve again. A monthly plan contributes twelve payments in each full modeled year. Promotional discounts are excluded from the reference snapshot. See [wage documentation](data/WAGES.md) and [price documentation](data/PRICES.md) for exact capture methods, provenance, and source limitations.

## Cost model

Let `w_role` be a captured median hourly wage, `h_role` a one-time build-hour assumption, `L = 1 + overhead_pct/100`, and `C = 1 + contingency_pct/100`.

```text
Build upfront = ((sum(h_role × w_role) × L) + tools + migration) × C
Buy upfront   = ((setup_hours × analyst_wage + training_hours × support_wage) × L)
                + buy_migration
```

Contingency is charged once against the entire build upfront subtotal. The buy alternative uses its own implementation, training, and migration assumptions. No unstated buy-side contingency is added. One-time implementation appears only in year one.

```text
Build recurring labor = (maintenance_hours × developer_wage
                         + support_hours × support_wage) × L
Buy recurring labor   = admin_hours × support_wage × L
```

Recurring labor, hosting/integration, and subscriptions all begin in year one. For year `y`, each category is multiplied by `(1 + its_growth_rate)^(y - 1)`. Labor uses the labor-growth assumption, subscriptions use subscription growth, and hosting/integration use other-cost growth. One-time costs do not escalate after they have been incurred. Workload and user count remain fixed for the chosen horizon.

The model uses Python `Decimal`. Each annual component is rounded to cents with `ROUND_HALF_UP`; annual totals sum those displayed components, and cumulative totals sum displayed annual totals. Build upfront loaded labor, tools, and migration are rounded to cents before they are summed; the contingency is rounded against that subtotal and then added. Other raw wage arithmetic is retained until its component is rounded. This prevents visible totals from disagreeing with their components. The original scenario's $96,288 first-year build figure is an upfront development estimate rounded to whole dollars, not this application's complete year-one ownership cost: recurring work is included here from year one.

The horizon is one to ten full years. Costs are nominal undiscounted cash amounts. Taxes, financing, inflation-adjusted purchasing power, revenue, productivity benefits, downtime, and exit charges are outside the model. Exclusion does not mean those costs are zero in a real acquisition.

## Capacity and unknowns

For an appointment-priced plan, the calculator selects the smallest documented tier covering the requested monthly volume. It does not interpolate between tiers or extrapolate beyond published capacity. A verified user cap must also cover the scenario. An unknown user cap, missing price for the selected billing method, or insufficient capacity leaves the option unavailable with a reason. The interface must not present an unavailable alternative as free.

A plan without a modeled appointment tier is not thereby certified to offer unlimited usage. The selected capacity checks concern only the fields captured in the model. Custom development is a cost scenario that assumes the proposed scope can be delivered; it has no independently demonstrated feasibility or fit advantage.

No feature-fit score is fabricated. Prices and advertised capacities do not establish security, data portability, integration quality, uptime, usability, or whether a vendor satisfies a particular company's mandatory requirements. Those remain matters for direct evidence and a pilot. A lower modeled cost is not a purchase recommendation.

## Sensitivity and reproducibility

The development-effort sweep changes only the one-time developer hours to 0.5, 0.75, 1, 1.25, 1.5, and 2 times their scenario value. Maintenance hours, support work, and all buy-side costs stay unchanged. Values outside the validated input range remain unavailable; they are not silently clipped. This one-variable analysis shows a modeled dependency, not a probability distribution or confidence interval.

The JSON export includes its inputs, model version, source identities, and annual components. The CSV export contains the annual cost comparison; save the JSON alongside it to retain the complete scenario. The baseline [analysis report](results/analysis.json) also includes independently calculated reference totals, source reconciliation, a zero-growth comparison, a monthly-billing comparison, and the development-effort sweep. The executed [notebook](notebooks/Software_Acquisition_Walkthrough.ipynb) explains the distinction between observed inputs and modeled results.

The application does not store user scenarios on a server. Stateless requests are simpler to inspect and reproduce, but users must save an export if they want to retain a scenario. Bundled data makes runs reproducible and free of runtime network dependencies; it also means a later advertised price change is not incorporated automatically. Source refreshes should create a new, dated baseline with new verification evidence rather than silently rewriting an earlier result.

## Verification boundaries

Unit and HTTP tests exercise validation and calculation behavior with isolated fixtures. The published scenario analysis uses the actual bundled source observations. Independent checks reconstruct the default costs from original decimal wage and price values, reconcile annual and cumulative components, verify a closed-form zero-growth result, and check that the single-variable sweep leaves the buy alternatives unchanged.

Passing arithmetic and software checks establishes that this implementation follows its stated rules. It does not validate development-hour estimates, forecast vendor price changes, prove operational suitability, or measure realized savings.
