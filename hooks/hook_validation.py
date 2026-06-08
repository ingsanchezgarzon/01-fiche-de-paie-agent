"""Hook: Pre-execution PDF validation.

Run this before conversion to catch corrupted, empty, or clearly
non-payslip files early — saving time on large batches.

Usage:
    from hooks.hook_validation import validate_pdf, filter_valid_pdfs

    valid, skipped = filter_valid_pdfs(Path("data/raw").glob("*.pdf"))
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# Minimum PDF file size to be considered non-empty (bytes).
MIN_PDF_BYTES = 10_000

# PDF magic bytes (every valid PDF starts with %PDF).
PDF_MAGIC = b"%PDF"

# Filenames that are known non-payslip documents (case-insensitive substrings).
KNOWN_NON_PAYSLIPS = (
    "year-end",
    "compensation statement",
    "incentive",
    "cdi ",
    " signed",
)


def validate_pdf(path: Path) -> tuple[bool, str]:
    """Check whether a PDF file is worth converting.

    Returns:
        (is_valid, reason)  — reason is empty when valid.
    """
    if not path.exists():
        return False, "file does not exist"

    size = path.stat().st_size
    if size < MIN_PDF_BYTES:
        return False, f"file too small ({size} bytes)"

    try:
        header = path.read_bytes()[:8]
    except OSError as exc:
        return False, f"cannot read file: {exc}"

    if not header.startswith(PDF_MAGIC):
        return False, "not a PDF (missing %PDF header)"

    name_lower = path.name.lower()
    for keyword in KNOWN_NON_PAYSLIPS:
        if keyword in name_lower:
            return False, f"non-payslip document (keyword: '{keyword}')"

    return True, ""


def filter_valid_pdfs(
    pdf_paths: list[Path] | "Generator",
) -> tuple[list[Path], list[tuple[Path, str]]]:
    """Filter a collection of PDF paths, validating each one.

    Returns:
        (valid_paths, [(skipped_path, reason), …])
    """
    valid, skipped = [], []
    for path in pdf_paths:
        ok, reason = validate_pdf(path)
        if ok:
            valid.append(path)
        else:
            skipped.append((path, reason))
            logger.warning("Skipping '%s': %s", path.name, reason)

    logger.info(
        "Validation: %d valid, %d skipped out of %d files.",
        len(valid), len(skipped), len(valid) + len(skipped),
    )
    return valid, skipped
