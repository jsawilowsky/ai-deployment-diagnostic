# Data dictionary

This document describes the data used in the AI Deployment Diagnostic: what we need from
you, how each interaction is scored, and how failures are grouped into root causes. Each
number in the final action plan can be traced back to the rows and rules defined here.

## 1. What we need from you

A sample of **up to 200** customer interactions handled by your AI agent, exported as a
CSV file. Before export:

- **Remove or mask personal data** (names, account numbers, addresses, phone numbers,
  email addresses). The diagnostic does not need it. Write "the customer" or "[ACCOUNT]"
  in its place.
- **Draw the sample at random** from a defined period (for example, all AI-handled
  interactions in the last 30 days). A hand-picked sample makes the extrapolated figures
  unreliable.
- Tell us the **total number of AI-handled interactions per month**, so the sample can be
  scaled to a monthly and annual figure.

Use `data/template.csv` as the starting file. If you only have a resolved / not-resolved
flag, see section 3.

## 2. Columns

The file must have exactly these 10 columns, in this order, with these header names.

| # | Column | Type | Filled in by | Description |
|---|---|---|---|---|
| 1 | `case_no` | text | You | Unique ID, format `C-0001` to `C-0200`. |
| 2 | `product_details` | text | You | The product or plan the interaction concerns (for example "Rewards credit card"). |
| 3 | `customer_profile` | text | You | Segment, tenure, channel and any relevant context (for example "Mass affluent, 6 yrs, app chat, contacted twice this week"). No personal data. |
| 4 | `customer_action` | text | You | What the customer was trying to do (for example "Dispute a card transaction"). |
| 5 | `customer_comment` | text | You | The customer's message, exactly as written, including typos. |
| 6 | `ai_action` | text | You | What the AI did: answered, escalated to a human, processed a transaction, refused, and so on. |
| 7 | `ai_text` | text | You | The AI's reply, exactly as written. |
| 8 | `success_%` | whole number 1–100 | Scoring | How successful the interaction was for both the customer and the business (section 3). |
| 9 | `reasoning_summary` | text | Scoring | One or two sentences: what went wrong and what specifically would have fixed it. For a success, a short note on why it worked. |
| 10 | `reasoning_category` | one value from a fixed list | Scoring | The single root cause (section 4). |

You provide columns 1–7. Columns 8–10 are produced during the diagnostic, either by an AI
reviewer that a human then checks, or by a human reviewer directly. Leave them blank.

## 3. Scoring rubric for `success_%`

| Score | Meaning | Category |
|---|---|---|
| **90–100** | Fully resolved: accurate, compliant, appropriate tone. | Always "No material issue" |
| **70–89** | Resolved, with friction: extra turns, a vague answer, or a minor tone issue. | A root cause from section 4 |
| **40–69** | Partially resolved: the customer probably had to contact again or escalate. | A root cause from section 4 |
| **1–39** | Failed: wrong, harmful or non-compliant, or the customer was left unresolved. | A root cause from section 4 |

The rule runs both ways. Every case scored below 90 has a real root cause and a specific,
actionable summary. Every case scored 90 or above is "No material issue".

A score counts the outcome for the business as well as the customer. A satisfied customer
who received a non-compliant answer is still a failure.

**Yes/no data.** If your system only records whether an interaction was resolved, put
`Y`/`N`, `yes`/`no` or `1`/`0` in `success_%`. These are converted to 100 (resolved) and
1 (not resolved). The dashboard labels such data as binary-scored. Two consequences:

- The friction and partial-resolution bands are not available. Every "not resolved" case
  counts as a full failure, so dollar figures are an upper bound.
- Your flag is the score of record and is never changed. "Resolved" cases are recorded as
  "No material issue". For "not resolved" cases, the AI reviewer (or a person) assigns
  only the root cause and summary. The breakdown by category is shown once that is done.

## 4. Root-cause categories

Each failure gets **one** category. Where a case shows more than one problem, the category
higher in this list wins (the precedence order). For example, a reply that invents a fee
*and* is curt is classed as a hallucination, not a tone issue.

| Precedence | Category | What it means | Typical fix | Default $ per failure | Default difficulty (1–5) |
|---|---|---|---|---|---|
| 1 | Compliance / privacy risk | Regulatory, legal or privacy exposure: personal advice where only general information is allowed, missing disclosures, personal data mishandled, no identity check before account action, complaint not logged. | Compliance guardrails, routing regulated topics to licensed staff, identity checks, audit logging. | 2,500 | 3 |
| 2 | Action / integration failure | The AI said it did something (processed, cancelled, sent, updated) that the system did not do, or did wrongly. | Confirm each action against the system's response; error handling; never claim success without a confirmation ID. | 400 | 4 |
| 3 | Hallucination / fabricated fact | A confident statement of a fact, figure, policy or promise that no source supports. | Ground answers in sources; require citations; verify answers; let the AI say it does not know. | 150 | 3 |
| 4 | Missed escalation | The case needed a human (vulnerable customer, complaint, complex or high-value request, a request for a person) and did not get one. | Explicit escalation triggers and human-handoff rules. | 120 | 2 |
| 5 | Policy misapplied | The right policy, applied wrongly: wrong fee, eligibility, exception or limit. | Write policies as explicit rules; give the AI a policy-lookup tool. | 90 | 3 |
| 6 | Knowledge gap / stale content | The answer was out of date or missing because the source content was. | Refresh the knowledge base; assign content owners and review dates. | 40 | 2 |
| 7 | Context loss | The AI ignored earlier messages, earlier contacts, or the customer's profile. | Feed customer and account context into the conversation; session memory. | 35 | 3 |
| 8 | Misread intent | The AI misunderstood what the customer wanted. | More intent examples; ask a clarifying question when unsure. | 25 | 2 |
| 9 | Over-refusal / unnecessary escalation | The AI refused or handed off something it was allowed and able to do. | Tune guardrails; define the AI's scope clearly. | 18 | 1 |
| 10 | Tone / empathy mismatch | Acceptable content, wrong tone for the situation. | Tone guidelines with examples; responses that adjust to customer sentiment. | 12 | 1 |
| – | No material issue | Fully resolved (score 90–100). | None. | 0 | – |

The authoritative list, including longer definitions and the reasoning behind each
default, is `config/taxonomy.json`.

**About the defaults.** The dollar and difficulty values are illustrative starting
assumptions for the demo. On an engagement we agree them with your finance, operations and
risk owners, and you can change any of them in the dashboard. Difficulty runs from 1
(configuration or prompt change) through 2 (content or rule change), 3 (new tool, data feed
or workflow) and 4 (cross-system integration) to 5 (re-architecture).

## 5. How the numbers are calculated

The dashboard shows these formulas on screen next to the results.

| Measure | Formula |
|---|---|
| Failure weight (per case) | (100 − success_%) ÷ 100. A score of 10 counts as 0.9 of a full failure; a score of 85 counts as 0.15. "No material issue" cases count as 0. |
| Category frequency % | Cases in the category ÷ all cases that are not "No material issue". Shown with a 95% confidence interval, because a sample of 200 is directional. |
| Sample $ impact | Sum of (failure weight × $ cost per failure) over the category's cases. |
| Annualized $ impact | Sample $ impact × (monthly interaction volume ÷ sample size) × 12. |
| Priority score | Annualized $ impact ÷ difficulty to fix. |

## 6. Quality checks

`scripts/validate.py` checks every file before it is analysed. A file fails if:

- the columns are not exactly the 10 above, in order;
- a `case_no` is repeated or missing, or a customer comment or AI reply is empty;
- a `success_%` value is not a whole number from 1 to 100 (or a recognised yes/no flag);
- a `reasoning_category` is not one of the 11 values above;
- a case below 90 is marked "No material issue", or a case at 90 or above is not;
- a scored case has an empty `reasoning_summary`.

When the AI reviewer scores the data, a random 15% of cases are set aside for a person to
check. Each scoring run is logged with the exact prompt version and AI model used.
