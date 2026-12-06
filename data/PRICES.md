# Published price observations

[prices.json](prices.json) contains **two plans, 30 capacity rows, and 60 monthly/annual price observations**, checked against vendor-owned pages on **December 6, 2026**. These are actual advertised price facts, not invented subscription prices or evidence of a purchase. The snapshot remains fixed when the app runs offline.

| Captured plan | Published allowance | Price representation |
|---|---|---|
| [Zoho FSM Professional](https://help.zoho.com/portal/en/kb/fsm/getting-started/articles/fsm-pricing) | 200 users; 29 appointment tiers | Total monthly and annual plan prices for each published allowance |
| [Housecall Pro Essentials](https://www.housecallpro.com/pricing/) | Five included users | USD189 monthly; USD1,788 annual cost from USD149 × 12 under annual billing |

Zoho's selected tier already includes its base charge. Adding that charge again would double count it. Workload means billable appointment usage: a multi-date service can consume several units under the vendor's [usage rules](https://help.zoho.com/portal/en/kb/fsm/work-order-management/articles/service-appointments). The calculator selects the next sufficient published allowance without interpolation.

Housecall Pro's [billing explanation](https://www.housecallpro.com/llm-info/) corroborates the monthly and annual alternatives. Introductory offers are excluded. No appointment-based price tier is modeled for this plan; that is not a claim of unlimited capacity. Industry packages, extra services, taxes, and quoted terms can differ.

Jobber was reviewed but omitted: the default view was a one-user selection, and its team/commitment combinations were not reconciled into a verified five-user quote. No earlier case price was silently reused.

[price_provenance.json](price_provenance.json) records sources, transformations, exclusions, and the SHA-256 of the distributed facts. Raw commercial webpages are not redistributed. Their separate response hashes are capture metadata and cannot be verified offline from this repository. The bundled facts can be checked against their hash; current vendor prices require a new source review.

Price availability establishes only that a documented price can be modeled. It does not establish workflow fit, operational capacity, vendor quality, or realized savings. Annual cost is not a statement about payment timing or cancellation rights. Vendor materials and trademarks retain their respective rights; the project's software license does not relicense them.
