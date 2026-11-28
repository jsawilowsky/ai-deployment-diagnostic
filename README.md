# AI Deployment Diagnostic

A small, auditable tool for a 2–3 day consulting sprint. It takes a sample of up to 200
customer interactions with a company's AI agent, scores each one, sorts the failures into
root-cause categories, and puts a dollar value and a fix difficulty on each category. The
output is a ranked, defensible plan to fix an AI deployment that is failing customers.

Every number can be traced back to its source: the rows, the scoring rubric, and a short
list of assumptions that the client agrees and can change.

> **All demo data in this repository is synthetic.** "Fernhollow Bank" is a fictional bank.
> No row describes a real person, customer or company.

![Dashboard: KPIs, assumptions and calculations, and the frequency vs dollar charts](docs/screenshot.png)

## The problem

When an AI agent underperforms, teams usually fix what they see most often. Frequency is
the wrong ranking. A few rare failures, such as a compliance breach or a payment the AI
claims it made but didn't, can cost more than hundreds of minor ones. This tool ranks
causes by **expected annualized cost ÷ effort to fix**, and shows the frequency ranking
next to it so the difference is visible.

In the demo data, the three most frequent causes (stale knowledge, misread intent, lost
context) make up 60% of failures. The top three by dollars are compliance, action
failures and missed escalations. The two rankings share no category in their top three.

## Method

1. **Score each interaction** (`success_%`, 1–100) against a fixed rubric:

   | Score | Meaning |
   |---|---|
   | 90–100 | Fully resolved, accurate, compliant, appropriate tone. Always "No material issue". |
   | 70–89 | Resolved with friction (extra turns, vague answer, minor tone issue). |
   | 40–69 | Partially resolved; the customer likely had to contact again or escalate. |
   | 1–39 | Failed: wrong, harmful or non-compliant, or the customer was left unresolved. |

2. **Assign one root cause** from a closed taxonomy of 10 failure categories plus
   "No material issue": knowledge gap, hallucination, misread intent, missed escalation,
   over-refusal, policy misapplied, action/integration failure, context loss, tone, and
   compliance/privacy risk. A precedence order settles cases with more than one problem.
   Each category has a definition, a typical fix lever, a default $ cost per failure and a
   default difficulty (1 = configuration change, 5 = re-architecture).
3. **Price and rank:**

   | Measure | Formula |
   |---|---|
   | failure_weight (per case) | (100 − success_%) ÷ 100; "No material issue" = 0 |
   | Frequency % | cases in category ÷ all failure cases, with a 95% Wilson interval |
   | Sample $ impact | Σ failure_weight × $ cost per failure |
   | Annualized $ impact | sample $ × (monthly volume ÷ sample size) × 12 |
   | Priority score | annualized $ ÷ difficulty |
   | Quadrant | Quick win = high $ and difficulty ≤ 2; Strategic = high $ and difficulty ≥ 3; else Low priority (high $ = at or above the median by default) |

Full definitions for a client audience: [docs/data_dictionary.md](docs/data_dictionary.md).
Taxonomy and defaults, with the reasoning for each: [config/taxonomy.json](config/taxonomy.json).

## Quick start

No installation is needed to view the dashboard.

- **Open `index.html`** in a browser. It works straight from disk and loads the synthetic
  demo data. Charts and CSV upload load two libraries (Chart.js, PapaParse) from a CDN, so
  they need an internet connection; the tables work without it.
- **Or deploy as-is** to GitHub Pages (Settings → Pages → deploy from the `main` branch,
  root folder) or Netlify (drag the folder in). There is no build step and no backend.

The Python scripts need Python 3.10+ and pandas (`pip install pandas`).

## Running it on client data

1. **Collect the sample.** Ask the client for a random sample of up to 200 AI-handled
   interactions in [data/template.csv](data/template.csv) format, with personal data
   removed (see the data dictionary), and their monthly AI-handled volume. Name the file
   `data/client_<name>.csv`; `.gitignore` keeps `data/client_*` out of git.
2. **Check the file.**
   ```bash
   python scripts/validate.py data/client_acme.csv
   ```
   It checks the schema, column order, unique case numbers, score range, categories and
   the rubric rule, and prints the distribution. If the client has only a resolved yes/no
   flag, put `Y`/`N` in `success_%`; the file passes with the categories marked as pending.
3. **Score it** (if the reasoning columns are empty). Preview first, then run:
   ```bash
   python scripts/score_cases.py data/client_acme.csv --dry-run
   ```
   ```bash
   export ANTHROPIC_API_KEY=...   # never commit keys; read from the environment only
   python scripts/score_cases.py data/client_acme.csv --limit 5
   python scripts/score_cases.py data/client_acme.csv
   ```
   This writes `data/client_acme_scored.csv` and never changes the input. For yes/no data,
   the client's flag is kept as the score; only unresolved cases go to the model, for a
   category and summary. Optional settings: `JUDGE_MODEL` and `JUDGE_EFFORT`.
4. **Review the human QA sample** in `data/human_review_sample.csv` (see Governance), fix
   any scores you disagree with in the scored file, and run `validate.py` again.
5. **Open the dashboard** and use *Load client CSV…*. Enter the client's monthly volume and
   replace the default $ costs and difficulties with agreed figures. Use *Save assumptions
   (JSON)* to keep a record of what was agreed.
6. **Export** the action plan as Markdown or CSV for the client report. The Markdown file
   includes the findings, your commentary, every calculation and the assumptions.

## Governance

- **Human review of the AI judge.** Every scoring run sets aside a random 15% of scored
  cases in `data/human_review_sample.csv`, with blank columns for a reviewer's score,
  category, agree/disagree and notes. The sampling seed is logged, so the sample can be
  reproduced. This measures how far the judge can be trusted before its scores reach a
  client report. It is a control, not a formality: review it before presenting results.
- **Data stays local.** The dashboard processes files only in the browser. Nothing is
  uploaded or stored on a server. Client files are excluded from git. The only external
  call anywhere is `score_cases.py` sending interaction text to the Anthropic API, and only
  when you run it with a key. Check that this is covered by your engagement terms and the
  client's data policy.
- **Judge prompt versioning.** [prompts/judge_prompt.md](prompts/judge_prompt.md) carries a
  `prompt_version`. Every run appends a record to `data/scoring_runs.jsonl`: timestamp,
  model requested and model that answered, effort, prompt version and SHA-256, taxonomy
  version and SHA-256, input file SHA-256, rows scored and failed, and the review-sample
  seed and case numbers. Any score can be traced to the exact prompt and model that
  produced it. Change the prompt only with a version bump.
- **Answers are checked.** The judge's output is forced into a JSON schema with the closed
  category list. The script then checks the score range and the 90-point rule and retries
  once if a rule is broken. Rows that still fail are left blank and listed, not guessed.
- **Secrets.** API keys are read from environment variables only. `.env` files are
  excluded from git.

## Demo data and the industry parameter

`data/sample_cases.csv` holds 200 hand-written synthetic interactions for Fernhollow Bank,
a fictional retail bank and wealth manager. It covers credit cards, savings, mortgages,
brokerage, retirement rollovers, wires, fraud disputes and fee waivers, across web chat,
app chat and WhatsApp. The mix is 45% resolved, 30% scored 40–89 and 25% scored 1–39. A
few rare, high-cost failures (personal investment advice to a near-retiree, account data
given to an unverified person, a $48,500 wire reported sent that never went) show why the
dollar ranking differs from the frequency ranking.

The industry is a parameter. To rebuild the demo for e-commerce, telecom or insurance, set
`INDUSTRY`, `COMPANY`, `PRODUCTS`, `CHANNELS`, `SEGMENTS` and `RARE_HIGH_COST` in
[prompts/synthetic_data_prompt.md](prompts/synthetic_data_prompt.md) (presets included)
and follow the brief there. After any change to the CSV, refresh the offline copy:

```bash
python scripts/validate.py data/sample_cases.csv --emit-js
```

## Limitations

- **A sample of 200 is directional.** Categories with only a few cases have wide
  confidence intervals (shown on screen); treat their frequency and cost as indicative.
- **Dollar values are assumptions.** The default $ cost per failure and difficulty
  scores are illustrative. On an engagement they come from the client's finance,
  operations and risk owners, and the result is only as good as those inputs.
- **One root cause per case.** Failures with several causes are assigned by precedence,
  so secondary causes are under-counted.
- **The AI judge can be wrong.** Its scores are a first pass, checked by the human review
  sample. With yes/no data, partial success can't be measured, so every unresolved case
  counts as a full failure and dollar figures are an upper bound. Cases the client marked
  as resolved are not reviewed by the judge.
- **Linear scaling.** Annualizing assumes the sample represents the month's traffic and
  that the month is typical of the year.

## Repository layout

```
index.html                     Dashboard (static; Chart.js and PapaParse from a CDN)
config/taxonomy.json           Categories, fix levers, default $ and difficulty, precedence
config/taxonomy.js             Offline copy for index.html (generated)
data/template.csv              Header-only template for client data
data/sample_cases.csv          200 synthetic interactions (demo)
data/sample_cases.js           Offline copy for index.html (generated)
docs/data_dictionary.md        Schema, rubric, taxonomy and formulas for clients
prompts/judge_prompt.md        Versioned LLM-as-judge prompt
prompts/synthetic_data_prompt.md  Industry parameters and brief for the demo data
scripts/validate.py            Validator and loader (pandas)
scripts/score_cases.py         Runs the judge prompt over a CSV (standard library + pandas)
```

## License

[MIT](LICENSE)
