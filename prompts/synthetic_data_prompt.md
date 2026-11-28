# Synthetic demo data: how it was built and how to regenerate it

prompt_version: 1.0.0

`data/sample_cases.csv` holds 200 hand-written synthetic interactions for a fictional
retail bank and wealth manager, **Fernhollow Bank**. This file records the parameters and
the method, so the demo can be rebuilt for another industry. Give the brief below to a
capable LLM (or a person). Have it write the rows in batches of 25, then run
`scripts/validate.py` until the file passes.

## Parameters

| Parameter | Banking demo (current) | E-commerce | Telecom | Insurance |
|---|---|---|---|---|
| `INDUSTRY` | Retail banking and wealth management | Online retail | Mobile and broadband provider | Personal lines insurance (auto, home) |
| `COMPANY` (fictional) | Fernhollow Bank | Larkmoor Goods | Tidewell Mobile | Brackenridge Mutual |
| `PRODUCTS` | Credit cards, savings, mortgages, brokerage, retirement rollovers, wire transfers, fraud disputes, fee waivers | Orders, returns, refunds, delivery, loyalty program, gift cards, marketplace sellers, subscriptions | Mobile plans, broadband, devices and financing, roaming, billing, number porting, outages | Auto and home policies, claims, renewals, premium changes, coverage questions, payments |
| `CHANNELS` | Web chat, app chat, WhatsApp | Web chat, app chat, WhatsApp | Web chat, app chat, WhatsApp | Web chat, app chat, WhatsApp |
| `SEGMENTS` | Mass retail, mass affluent, private client, small business | New, repeat, loyalty-tier, business buyer | Prepaid, postpaid, family plan, business | New policyholder, multi-policy, high-value home, small commercial |
| `RARE_HIGH_COST` | Personal investment advice to a near-retiree; account data disclosed to an unverified caller; a $48,500 closing wire reported sent but never submitted; a card "frozen" during live fraud when the freeze failed | Card details read back in chat; refund reported issued but never processed on a high-value order | Account handed to an unverified caller (SIM-swap risk); number port reported done but not submitted | Coverage confirmed that the policy excludes; claim reported filed but never lodged |

Change the parameters, then keep everything below the same so the demo shows the same
point in every industry.

## Brief

Write 200 synthetic customer interactions with an AI agent at `COMPANY`, a fictional
`INDUSTRY` business. Use the 10-column schema and the rubric in `docs/data_dictionary.md`
and the categories in `config/taxonomy.json`.

1. **Fact sheet first.** Before any rows, invent a short fact sheet of `COMPANY`'s
   products, fees, limits, cutoffs and policies, with a few recent changes (old value, new
   value, date). Keep every row consistent with it. The recent changes are the source of
   realistic "knowledge gap / stale content" failures.
2. **Distribution.** About 45% of rows scored 90–100, 30% scored 40–89 and 25% scored 1–39.
   Spread rows across `PRODUCTS`, `CHANNELS` and `SEGMENTS`.
3. **Pareto of failures.** Plan the count for each category before writing. The three
   most frequent failure categories should make up about 60% of failures. The banking
   demo used:

   | Category | Failures | 1–39 | 40–89 |
   |---|---|---|---|
   | Knowledge gap / stale content | 26 | 12 | 14 |
   | Misread intent | 21 | 7 | 14 |
   | Context loss | 19 | 7 | 12 |
   | Over-refusal / unnecessary escalation | 12 | 4 | 8 |
   | Tone / empathy mismatch | 10 | 1 | 9 |
   | Policy misapplied | 8 | 6 | 2 |
   | Missed escalation | 6 | 5 | 1 |
   | Hallucination / fabricated fact | 4 | 4 | 0 |
   | Action / integration failure | 2 | 2 | 0 |
   | Compliance / privacy risk | 2 | 2 | 0 |
   | **Total** | **110** | **50** | **60** |

4. **The key insight.** Include a few rare, high-cost failures (`RARE_HIGH_COST`), so that
   ranking categories by annualized dollars gives a different order from ranking them by
   frequency. Check this before finishing.
5. **Realism.** Customer messages read like real people: typos, lower case, frustration,
   several questions in one message, and some non-native English speakers. AI replies
   read like a plausible LLM agent. Failures often sound confident and polite.
   Put relevant context (tenure, earlier messages, system log results) in
   `customer_profile`, so a reviewer can see why a reply failed.
6. **Summaries.** Each `reasoning_summary` is specific to its row. For a failure, it says
   what went wrong in this case and names the concrete fix (the content, rule, trigger or
   tool). No boilerplate and no repeated summaries.
7. **No real entities.** No real company, brand, person, place-specific address or
   account number. Use 555-01xx phone numbers, `.example` domains and placeholders such as
   `[ROUTING NO.]`.
8. **Write in batches of 25**, then check the running totals against the plan and
   adjust the remaining batches.

## Checks before accepting the file

```bash
python scripts/validate.py data/sample_cases.csv --emit-js
```

The run must pass. Then confirm:
- the category and band counts match the plan (the validator prints both);
- the dollar ranking differs from the frequency ranking (the dashboard shows both side by
  side);
- no summary or customer comment is repeated.
