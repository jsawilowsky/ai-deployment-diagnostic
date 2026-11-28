# Data folder

**`sample_cases.csv` is synthetic.** All 200 interactions were written for this demo.
"Fernhollow Bank" is a fictional bank. Its products, fees, rates, branches and policies
are invented. No row describes a real person, customer or company. Phone numbers use the
reserved 555-01xx range, and the routing number is a placeholder.

| File | What it is |
|---|---|
| `template.csv` | Header row only. Start client data from this. |
| `sample_cases.csv` | 200 synthetic, scored interactions for the demo. |
| `sample_cases.js` | The same data as JavaScript, so `index.html` works when opened from disk. Regenerate with `python scripts/validate.py data/sample_cases.csv --emit-js`. Do not edit by hand. |
| `client_*` | Client files. Excluded from git by `.gitignore`. Never commit them. |
| `human_review_sample.csv`, `scoring_runs.jsonl` | Written by `scripts/score_cases.py`. Excluded from git. |

How the demo data was built, and how to regenerate it for another industry:
`prompts/synthetic_data_prompt.md`.
