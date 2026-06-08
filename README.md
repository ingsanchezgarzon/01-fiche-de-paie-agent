# French Payslip ETL Pipeline

> **PDF → Markdown → Excel** — modular, reusable, ready for AI agents.

A local ETL pipeline that converts French payslips (fiches de paie) into a clean,
analysis-ready Excel file using Microsoft's **MarkItDown** for document conversion
and a regex-based parser that handles two ELC payslip templates automatically.

```
data/raw/*.pdf
    │
    ▼  Hook (validation) — filters corrupt/non-payslip files early
    │
    ▼  Skill: DocumentConversionSkill — PDF → Markdown (MarkItDown)
    │
data/interim/*.md
    │
    ▼  Skill: PayslipParserSkill — extracts 10 financial fields per month
    │
    ▼  consolidate + dedup + sort chronologically
    │
    ▼  export Excel (freeze pane, auto-filter, auto-column width)
    │
data/output/historico_nominas.xlsx
    │
    ▼  Hook (notifier) — console summary + optional Teams/Slack
```

## Features

- **Two payslip templates** detected automatically: classic "BULLETIN DE PAIE"
  (2022 → ~mid-2024) and the newer "ELCE" format (Sep-2024 →).
- **Fault-tolerant**: a failed PDF is logged and skipped; the rest continue.
- **Idempotent**: re-running only processes new/changed PDFs.
- **Locale-aware**: handles both European (`4.918,00`) and US (`4,618.00`)
  number formatting in the same batch.
- **Privacy-safe**: `data/` is gitignored. Sample anonymised `.md` files
  in `samples/` let the community test without real payslips.
- **CI-ready**: 37-test suite (`pytest`) passes with no MarkItDown dependency
  — GitHub Actions runs on plain `pandas + openpyxl + tqdm`.

## Project structure

```
.
├── main.py                         # Orchestrator (Skills + Hooks)
├── skills/
│   ├── skill_converter.py          # Skill: PDF → Markdown (MarkItDown)
│   └── skill_parser.py             # Skill: Markdown → structured dict
├── hooks/
│   ├── hook_validation.py          # Hook: pre-execution PDF validation
│   └── hook_notifier.py            # Hook: post-execution notifications
├── src/                            # Core parsing engine (validated logic)
│   ├── converter.py
│   ├── parser.py
│   └── pipeline.py                 # Alternative entry point (src/pipeline.py)
├── samples/
│   ├── sample_format_b_elce.md     # Anonymised ELCE-format payslip
│   └── sample_format_a_classic.md  # Anonymised classic-format payslip
├── tests/
│   └── test_parser.py              # 37 pytest tests (no real data needed)
├── data/                           # gitignored
│   ├── raw/                        # Input PDFs
│   ├── interim/                    # Intermediate .md files
│   └── output/                     # historico_nominas.xlsx
├── requirements.txt
└── .github/workflows/ci.yml
```

## Quick start

### 1. Clone & set up environment

```bash
git clone https://github.com/fesan818181/french-payslip-etl.git
cd french-payslip-etl
```

**With Conda (recommended — includes MarkItDown):**

```bash
conda create -n payslip-env python=3.11
conda activate payslip-env
pip install "markitdown[all]"
pip install -r requirements.txt
```

**Without MarkItDown (tests only, no PDF conversion):**

```bash
pip install -r requirements.txt   # pandas, openpyxl, tqdm, pytest
```

### 2. Add your PDFs

Place your payslip PDFs in `data/raw/`. If your PDFs are in the project root,
use the `--copy` flag and they will be copied automatically (originals preserved).

### 3. Run the pipeline

```bash
# Copy PDFs from project root → data/raw, then run full pipeline:
python main.py --copy

# Process only new PDFs (subsequent runs, idempotent):
python main.py

# Custom input folder:
python main.py --raw /path/to/pdfs --output results/output.xlsx

# Validate PDFs without converting (quick sanity check):
python main.py --dry-run
```

The result is written to `data/output/historico_nominas.xlsx`.

### 4. Run the tests

```bash
pytest tests/ -v
```

No MarkItDown or real payslips required — tests run against the anonymised
samples in `samples/`.

## Output columns

| Column | Description |
|---|---|
| Periodo / Año / Mes / Fecha | Payslip period |
| Salaire Brut | Total gross (includes bonuses/premiums) |
| Cotis. Salariales | Total employee social contributions |
| Cotis. Patronales | Total employer social contributions |
| Net Imposable | Taxable net income |
| Impôt (PAS) | Income-tax withholding (prélèvement à la source) |
| Net antes de Impuesto | Net before income tax |
| Net à Payer (banco) | Amount transferred to bank account |
| Formato | Template version ("A" classic or "B" ELCE) |
| Archivo | Source filename (for traceability) |

## Using Skills in your own project

```python
from skills.skill_converter import DocumentConversionSkill
from skills.skill_parser import PayslipParserSkill

# Convert a single PDF to Markdown
converter = DocumentConversionSkill()
markdown_text = converter.execute("payslips/janvier_2026.pdf")

# Parse a payslip Markdown string
parser = PayslipParserSkill()
record = parser.execute(markdown_text, source_name="janvier_2026")
print(record["net_a_payer"])  # → 3585.91

# Batch: convert all PDFs in a folder, parse all .md files
md_paths, errors = converter.execute_batch(input_dir="data/raw/", output_dir="data/interim/")
records, excluded, unrecognised = parser.execute_batch(md_paths)
```

## Hooks

### Hook: Validation (pre-execution)

Filters PDFs before conversion to avoid wasting time on corrupted or
non-payslip files (Year-End statements, employment contracts, etc.).

```python
from hooks.hook_validation import filter_valid_pdfs
from pathlib import Path

valid, skipped = filter_valid_pdfs(sorted(Path("data/raw").glob("*.pdf")))
# skipped → [(path, reason), …]
```

### Hook: Notifier (post-execution)

Logs a structured run summary to the console. Extend with Teams or Slack:

```bash
# Enable Teams notifications:
export TEAMS_WEBHOOK_URL="https://outlook.office.com/webhook/..."

# Enable Slack notifications:
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
```

## Supported payslip formats

| Format | Template name | Period | Detection |
|---|---|---|---|
| A | "BULLETIN DE PAIE" classic | 2022 → ~Aug 2024 | `PERIODE D'EMPLOI` keyword |
| B | "ELCE" new | Sep 2024 → present | `Mois/année paie` keyword |

> **⚠️ Privacy notice:** Never commit real payslip PDFs or the generated Excel
> to version control. The `data/` directory is gitignored by default.
> Use the anonymised samples in `samples/` for demos and community testing.

## Contributing

1. Fork the repository.
2. Run `pytest tests/ -v` — all 37 tests must pass.
3. If adding a new parser feature, add a corresponding test in `tests/test_parser.py`.
4. Open a pull request — CI will validate automatically.

## License

MIT
