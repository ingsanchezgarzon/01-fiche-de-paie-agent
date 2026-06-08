"""Skill: Extract structured data from French payslip Markdown.

Supports two ELC payslip templates automatically detected from content:
  - Format A  "BULLETIN DE PAIE" classic  (2022 → ~mid-2024)
  - Format B  "ELCE" new                  (~Sep-2024 → present)

Usage:
    from skills.skill_parser import PayslipParserSkill

    skill = PayslipParserSkill()
    record = skill.execute(markdown_text, source_name="jan_2026.md")
    # → dict with period, brut, net, tax, cotisations… or None if not a payslip
"""

from __future__ import annotations

import logging
from pathlib import Path

# Delegate all logic to the validated engine in src/
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import parser as _engine  # noqa: E402

logger = logging.getLogger(__name__)

# Re-export helpers so callers don't need to import from src/
parse_amount = _engine.parse_amount
parse_cents = _engine.parse_cents
is_payslip = _engine.is_payslip
detect_format = _engine.detect_format


class PayslipParserSkill:
    """Extracts key financial fields from a French payslip Markdown string.

    Fields returned (all monetary values are Python floats in EUR):
        periodo            "YYYY-MM"
        anio / mes / fecha date components
        salaire_brut       Total gross (including bonuses)
        cotisations_salariales / cotisations_patronales
        net_imposable      Taxable net
        impot_pas          Income-tax withholding (PAS)
        net_avant_impot    Net before tax
        net_a_payer        Amount actually transferred to bank account
        formato            "A" or "B"
        archivo            source filename (for traceability)
    """

    def execute(self, markdown_text: str, source_name: str = "") -> dict | None:
        """Parse a payslip Markdown string.

        Returns a dict on success, or None if the document is not a payslip
        (Year-End statements, employment contracts, etc. are filtered out).
        """
        return _engine.parse_md(markdown_text, source_name)

    def execute_batch(self, md_paths: list[Path]) -> tuple[list[dict], int, int]:
        """Parse a list of .md files.

        Returns:
            (records, n_excluded_non_payslips, n_unrecognised_format)
        """
        records, excluded, unrecognised = [], 0, 0
        for path in md_paths:
            text = path.read_text(encoding="utf-8")
            if not is_payslip(text):
                excluded += 1
                logger.info("Excluded (not a payslip): %s", path.stem)
                continue
            fmt = detect_format(text)
            if fmt is None:
                unrecognised += 1
                logger.warning("Unrecognised format: %s", path.stem)
                continue
            record = self.execute(text, path.stem)
            if record:
                records.append(record)
        return records, excluded, unrecognised
