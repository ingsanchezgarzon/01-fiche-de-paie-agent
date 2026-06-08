"""Orquestador ETL (main): PDF -> Markdown -> extraccion -> Excel consolidado.

Uso:
    conda activate markitdown_env
    python src/pipeline.py            # ejecuta E + T + L
    python src/pipeline.py --copy     # ademas copia los PDF de la raiz a data/raw

Estructura de rutas (relativa a la raiz del proyecto):
    data/raw/      PDFs de nominas
    data/interim/  .md intermedios
    data/output/   historico_nominas.xlsx
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

import pandas as pd

# Permite ejecutar tanto "python src/pipeline.py" como "python -m src.pipeline".
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src import converter, parser
else:
    from . import converter, parser

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
INTERIM_DIR = ROOT / "data" / "interim"
OUTPUT_DIR = ROOT / "data" / "output"
OUTPUT_XLSX = OUTPUT_DIR / "historico_nominas.xlsx"

# Orden y etiquetas de las columnas del Excel final.
COLUMNS = [
    "periodo", "anio", "mes", "fecha",
    "salaire_brut", "cotisations_salariales", "cotisations_patronales",
    "net_imposable", "impot_pas", "net_avant_impot", "net_a_payer",
    "formato", "archivo",
]
COLUMN_LABELS = {
    "periodo": "Periodo",
    "anio": "Año",
    "mes": "Mes",
    "fecha": "Fecha",
    "salaire_brut": "Salaire Brut",
    "cotisations_salariales": "Cotis. Salariales",
    "cotisations_patronales": "Cotis. Patronales",
    "net_imposable": "Net Imposable",
    "impot_pas": "Impôt (PAS)",
    "net_avant_impot": "Net antes de Impuesto",
    "net_a_payer": "Net à Payer (banco)",
    "formato": "Formato",
    "archivo": "Archivo",
}

logger = logging.getLogger("pipeline")


def copy_pdfs_to_raw() -> int:
    """Copia los PDF de la raiz del proyecto a data/raw/ (conserva originales)."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    copied = 0
    for pdf in sorted(ROOT.glob("*.pdf")):
        dest = RAW_DIR / pdf.name
        if not dest.exists() or pdf.stat().st_mtime > dest.stat().st_mtime:
            shutil.copy2(pdf, dest)
            copied += 1
    logger.info("PDFs copiados a data/raw: %d (de %d en la raiz).",
                copied, len(list(ROOT.glob('*.pdf'))))
    return copied


def extract_rows(md_paths: list[Path]) -> tuple[list[dict], int, int]:
    """Parsea cada .md. Devuelve (filas, n_excluidas, n_sin_formato)."""
    rows: list[dict] = []
    excluidas = sin_formato = 0
    for md in md_paths:
        text = md.read_text(encoding="utf-8")
        row = parser.parse_md(text, md.stem)
        if row is None:
            if not parser.is_payslip(text):
                excluidas += 1
            else:
                sin_formato += 1
            continue
        rows.append(row)
    return rows, excluidas, sin_formato


def consolidate(rows: list[dict]) -> tuple[pd.DataFrame, int]:
    """Crea el DataFrame, deduplica por periodo (prefiere Formato B) y ordena."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df, 0

    for col in COLUMNS:
        if col not in df.columns:
            df[col] = None
    df = df[COLUMNS]

    # Dedup por periodo: el Formato B (mas fiable) gana sobre el A. Las filas
    # sin periodo (None) no se deduplican entre si para no colapsarlas.
    df["_pref"] = df["formato"].map({"B": 0, "A": 1}).fillna(2)
    con_periodo = df[df["periodo"].notna()].copy()
    sin_periodo = df[df["periodo"].isna()].copy()
    before = len(con_periodo)
    con_periodo = (con_periodo.sort_values(["periodo", "_pref"])
                   .drop_duplicates(subset="periodo", keep="first"))
    duplicados = before - len(con_periodo)

    df = (pd.concat([con_periodo, sin_periodo], ignore_index=True)
            .drop(columns="_pref")
            .sort_values("fecha", na_position="last")
            .reset_index(drop=True))
    return df, duplicados


def export_excel(df: pd.DataFrame, path: Path) -> None:
    """Exporta el DataFrame a Excel con cabecera legible, congelada y autofiltro."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.rename(columns=COLUMN_LABELS)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        out.to_excel(writer, sheet_name="Nominas", index=False)
        ws = writer.sheets["Nominas"]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for column_cells in ws.columns:
            width = max(len(str(c.value)) if c.value is not None else 0
                        for c in column_cells) + 2
            ws.column_dimensions[column_cells[0].column_letter].width = min(width, 40)


def run(do_copy: bool = False) -> pd.DataFrame:
    if do_copy:
        copy_pdfs_to_raw()

    md_paths = converter.convert_all(RAW_DIR, INTERIM_DIR)
    rows, excluidas, sin_formato = extract_rows(md_paths)
    df, duplicados = consolidate(rows)

    if df.empty:
        logger.warning("No se extrajeron nominas. Revisa data/raw y data/interim.")
    else:
        export_excel(df, OUTPUT_XLSX)

    print("\n=== Resumen del pipeline ===")
    print(f"  PDFs convertidos/disponibles : {len(md_paths)}")
    print(f"  Nominas parseadas            : {len(rows)}")
    print(f"  Documentos excluidos (no nomina): {excluidas}")
    print(f"  Formato no reconocido        : {sin_formato}")
    print(f"  Duplicados resueltos         : {duplicados}")
    print(f"  Filas finales en Excel       : {len(df)}")
    if not df.empty:
        print(f"  Excel generado en            : {OUTPUT_XLSX}")
    return df


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    ap = argparse.ArgumentParser(description="Pipeline ETL de fichas de pago.")
    ap.add_argument("--copy", action="store_true",
                    help="Copia los PDF de la raiz del proyecto a data/raw antes de procesar.")
    args = ap.parse_args()
    run(do_copy=args.copy)


if __name__ == "__main__":
    main()
