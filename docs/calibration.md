# Finance calibration

## Wave 1 assumptions

The scenario files list these values as editable assumptions. Money is in PKR.

| Input | Service | Product |
| --- | --- | --- |
| Owner draw per 30 days | 40,000 | 40,000 |
| Lead acquisition | 3 organic leads per week and 650 per paid lead | Organic visits plus paid visits |
| Proposals and wins | 50% of leads reach proposal. The starting win rate is 25%. | Conversion varies with price and quality. |
| Sales and delivery | Sales take 3–10 days. Projects take 5–10 days. | The courier remits cash-on-delivery sales after 5 days. |
| Project payment | 30% advance and balance due after 15 days by default | The supplier can offer credit. Cash-on-delivery orders have more returns. |
| Payment risk | 8% defaults. 20% of payments can be 10 days late. | Returns and courier delays affect available cash. |
| Itemized costs | Studio, software, backup power, advertising, platform fees, and contractors | Operating costs, advertising, packing at 45 per shipment, and courier fees |

The engine charges the owner draw in the ledger. Daily rounding preserves the full 30-day amount. Earlier saved runs keep their original engine rules.

## Archetypes

Each row uses seed 2026 and 200 stress trials from `backend/tests/test_archetypes.py`. Median margin includes trials that earned revenue. Payback is from the original run.

| Archetype | Score | Profit chance | Ruin chance | Median margin | Payback day | Stress time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Strong consulting | 58 | 62.5% | 0% | 28.34% | 25 | 1.342 s |
| Baseline AI consulting | 48 | 40% | 0% | −0.13% | 25 | 1.198 s |
| Underpriced service | 23 | 0% | 0% | −165.24% | Not reached | 1.086 s |
| Overspent marketing | 15 | 0% | 100% | −41.91% | Not reached | 1.032 s |
| Heavy cash-on-delivery returns | 10 | 0% | 100% | −34.96% | Not reached | 1.320 s |
| No stock buffer | 18 | 0% | 36.5% | No revenue | Not reached | 0.730 s |

The baseline uses PKR 100,000 capital and a PKR 50,000 fee. The score spread is 48 points. None of the six original runs paid back on day 1. These are simulated outcomes.
