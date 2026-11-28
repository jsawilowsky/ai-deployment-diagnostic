# AI Deployment Diagnostic

Work in progress. Phase 1 (template and method) is complete; the full README comes in the final phase.

- Method and schema: [docs/data_dictionary.md](docs/data_dictionary.md)
- Taxonomy and default assumptions: [config/taxonomy.json](config/taxonomy.json)
- Judge prompt: [prompts/judge_prompt.md](prompts/judge_prompt.md)
- Validate a file: `python scripts/validate.py data/template.csv`
- Score a file: `python scripts/score_cases.py <file.csv> --dry-run` (needs `ANTHROPIC_API_KEY` without `--dry-run`)

All demo data in this repository is synthetic.
