"""Fase E (Extraer): conversion masiva de PDF -> Markdown con MarkItDown.

Recorre la carpeta de PDFs de entrada y genera un .md por cada uno en la
carpeta intermedia. Es tolerante a fallos: si un PDF falla, registra el error
y continua con los demas. Es idempotente: salta los .md ya generados que sean
mas recientes que su PDF de origen.
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover - tqdm es opcional
    def tqdm(iterable, **_kwargs):
        return iterable


def convert_pdf(pdf_path: Path, out_dir: Path) -> Path | None:
    """Convierte un unico PDF a .md. Devuelve la ruta del .md o None si falla."""
    from markitdown import MarkItDown

    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / (pdf_path.stem + ".md")
    try:
        result = MarkItDown().convert(str(pdf_path))
        md_path.write_text(result.text_content, encoding="utf-8")
        return md_path
    except Exception as exc:  # noqa: BLE001 - tolerante a fallos por diseno
        logger.error("Fallo al convertir %s: %s", pdf_path.name, exc)
        return None


def _needs_conversion(pdf_path: Path, md_path: Path) -> bool:
    """True si el .md no existe o es mas antiguo que el PDF de origen."""
    if not md_path.exists():
        return True
    return pdf_path.stat().st_mtime > md_path.stat().st_mtime


def convert_all(raw_dir: Path, interim_dir: Path) -> list[Path]:
    """Convierte todos los PDF de raw_dir a interim_dir.

    Devuelve la lista de rutas .md disponibles (recien convertidas + cacheadas).
    """
    raw_dir = Path(raw_dir)
    interim_dir = Path(interim_dir)
    interim_dir.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(raw_dir.glob("*.pdf"))
    if not pdfs:
        logger.warning("No se encontraron PDFs en %s", raw_dir)
        return []

    md_paths: list[Path] = []
    converted = skipped = failed = 0
    for pdf in tqdm(pdfs, desc="Convirtiendo PDF -> MD", unit="pdf"):
        md_path = interim_dir / (pdf.stem + ".md")
        if not _needs_conversion(pdf, md_path):
            md_paths.append(md_path)
            skipped += 1
            continue
        result = convert_pdf(pdf, interim_dir)
        if result is not None:
            md_paths.append(result)
            converted += 1
        else:
            failed += 1

    logger.info(
        "Conversion finalizada: %d convertidos, %d cacheados, %d fallidos.",
        converted, skipped, failed,
    )
    return md_paths
