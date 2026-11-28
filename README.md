# AI Deployment Diagnostic

Work in progress. Phases 1 (template and method) and 2 (synthetic data) are complete; the full README comes in the final phase.

- Method and schema: [docs/data_dictionary.md](docs/data_dictionary.md)
- Taxonomy and default assumptions: [config/taxonomy.json](config/taxonomy.json)
- Judge prompt: [prompts/judge_prompt.md](prompts/judge_prompt.md)
- Validate a file: `python scripts/validate.py data/template.csv`
- Score a file: `python scripts/score_cases.py <file.csv> --dry-run` (needs `ANTHROPIC_API_KEY` without `--dry-run`)

## Demo data and industry parameter

`data/sample_cases.csv` contains 200 **synthetic** interactions for **Fernhollow Bank**, a
fictional retail bank and wealth manager. No row describes a real person or company.

The industry is a parameter. To rebuild the demo for e-commerce, telecom or insurance,
set `INDUSTRY`, `COMPANY`, `PRODUCTS`, `CHANNELS`, `SEGMENTS` and `RARE_HIGH_COST` in
[prompts/synthetic_data_prompt.md](prompts/synthetic_data_prompt.md) (presets included)
and follow the brief there.
