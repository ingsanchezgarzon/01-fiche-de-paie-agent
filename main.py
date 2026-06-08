"""Payslip ETL Pipeline — main orchestrator.

Wires together Skills and Hooks to produce a clean Excel from raw PDF payslips.

    conda activate markitdown_env
    python main.py --copy          # copy PDFs from root, then run full pipeline
    python main.py                 # process only new PDFs (idempotent)
    python main.py --raw data/raw  # custom input folder
    python main.py --dry-run       # validate PDFs without converting

Architecture:
    Hook (validation)  →  Skill (convert PDF→MD)  →
    Skill (parse MD)   →  consolidate & dedup      →
    export Excel       →  Hook (notify)
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

import pandas as pd

from skills.skill_converter import DocumentConversionSkill
from skills.skill_parser import PayslipParserSkill
from hooks.hook_validation import filter_valid_pdfs
from hooks.hook_notifier import PipelineStats, notify

# ---------------------------------------------------------------------------
# Default paths (relative to project root)
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
INTERIM_DIR = ROOT / "data" / "interim"
OUTPUT_DIR = ROOT / "data" / "output"
OUTPUT_XLSX = OUTPUT_DIR / "historico_nominas.xlsx"

COLUMNS = [
    "periodo", "anio", "mes", "fecha",
    "salaire_brut", "cotisations_salariales", "cotisations_patronales",
    "net_imposable", "impot_pas", "net_avant_impot", "net_a_payer",
    "formato", "archivo",
]
COLUMN_LABELS = {
    "periodo": "Periodo", "anio": "Año", "mes": "Mes", "fecha": "Fecha",
    "salaire_brut": "Salaire Brut",
    "cotisations_salariales": "Cotis. Salariales",
    "cotisations_patronales": "Cotis. Patronales",
    "net_imposable": "Net Imposable",
    "impot_pas": "Impôt (PAS)",
    "net_avant_impot": "Net antes de Impuesto",
    "net_a_payer": "Net à Payer (banco)",
    "formato": "Formato", "archivo": "Archivo",
}

logger = logging.getLogger("main")


# ---------------------------------------------------------------------------
# Pipeline steps
# ---------------------------------------------------------------------------

def copy_pdfs(source_dir: Path, raw_dir: Path) -> int:
    """Copy PDFs from source_dir to raw_dir, preserving originals."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for pdf in sorted(source_dir.glob("*.pdf")):
        dest = raw_dir / pdf.name
        if not dest.exists() or pdf.stat().st_mtime > dest.stat().st_mtime:
            shutil.copy2(pdf, dest)
            copied += 1
    logger.info("Copied %d PDFs → %s", copied, raw_dir)
    return copied


def consolidate(records: list[dict]) -> tuple[pd.DataFrame, int]:
    """Build DataFrame, dedup by period (Format B wins over A), sort by date."""
    df = pd.DataFrame(records)
    if df.empty:
        return df, 0

    for col in COLUMNS:
        if col not in df.columns:
            df[col] = None
    df = df[COLUMNS]

    df["_pref"] = df["formato"].map({"B": 0, "A": 1}).fillna(2)
    with_period = df[df["periodo"].notna()].copy()
    no_period = df[df["periodo"].isna()].copy()
    before = len(with_period)
    with_period = (
        with_period.sort_values(["periodo", "_pref"])
        .drop_duplicates(subset="periodo", keep="first")
    )
    duplicates = before - len(with_period)

    df = (
        pd.concat([with_period, no_period], ignore_index=True)
        .drop(columns="_pref")
        .sort_values("fecha", na_position="last")
        .reset_index(drop=True)
    )
    return df, duplicates


def export_excel(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.rename(columns=COLUMN_LABELS)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        out.to_excel(writer, sheet_name="Nominas", index=False)
        ws = writer.sheets["Nominas"]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col_cells in ws.columns:
            width = max(
                len(str(c.value)) if c.value is not None else 0
                for c in col_cells
            ) + 2
            ws.column_dimensions[col_cells[0].column_letter].width = min(width, 40)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run(
    raw_dir: Path = RAW_DIR,
    interim_dir: Path = INTERIM_DIR,
    output_path: Path = OUTPUT_XLSX,
    copy_from: Path | None = None,
    dry_run: bool = False,
) -> pd.DataFrame:
    """Execute the full ETL pipeline and return the final DataFrame."""
    errors: list[str] = []

    # Optional: copy PDFs from a source folder to raw_dir.
    if copy_from:
        copy_pdfs(copy_from, raw_dir)

    # --- Hook: validate PDFs before conversion ---
    all_pdfs = sorted(raw_dir.glob("*.pdf"))
    valid_pdfs, skipped = filter_valid_pdfs(all_pdfs)
    for path, reason in skipped:
        logger.info("Pre-filter skipped '%s': %s", path.name, reason)

    if dry_run:
        print(f"\nDry-run: {len(valid_pdfs)} valid PDFs, {len(skipped)} skipped.")
        return pd.DataFrame()

    # --- Skill: Convert PDF → Markdown ---
    converter = DocumentConversionSkill(skip_existing=True)
    md_paths, conversion_errors = converter.execute_batch(
        input_dir=raw_dir,
        output_dir=interim_dir,
    )
    errors.extend(conversion_errors)

    # --- Skill: Parse Markdown → structured records ---
    parser = PayslipParserSkill()
    records, excluded, unrecognised = parser.execute_batch(md_paths)
    if unrecognised:
        errors.append(f"{unrecognised} files with unrecognised format")

    # --- Consolidate, dedup, sort ---
    df, duplicates = consolidate(records)

    # --- Export to Excel ---
    if not df.empty:
        export_excel(df, output_path)
    else:
        logger.warning("No payslips extracted — Excel not generated.")

    # --- Hook: notify on completion ---
    stats = PipelineStats(
        pdfs_processed=len(md_paths),
        payslips_parsed=len(records),
        excluded=excluded,
        duplicates_resolved=duplicates,
        final_rows=len(df),
        output_path=output_path,
        errors=errors,
    )
    notify(stats)

    return df


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    ap = argparse.ArgumentParser(
        description="Payslip ETL Pipeline — PDF → Markdown → Excel.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument(
        "--copy", action="store_true",
        help="Copy PDFs from the project root to data/raw before processing.",
    )
    ap.add_argument(
        "--raw", type=Path, default=RAW_DIR, metavar="DIR",
        help="Folder with input PDF files (default: data/raw).",
    )
    ap.add_argument(
        "--output", type=Path, default=OUTPUT_XLSX, metavar="FILE",
        help="Path for the output Excel file.",
    )
    ap.add_argument(
        "--dry-run", action="store_true",
        help="Validate PDFs without converting or generating Excel.",
    )
    args = ap.parse_args()

    run(
        raw_dir=args.raw,
        copy_from=ROOT if args.copy else None,
        output_path=args.output,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
