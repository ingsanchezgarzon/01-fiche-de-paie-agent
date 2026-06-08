"""Tests for the PayslipParserSkill using the anonymised sample files.

Run with:  python -m pytest tests/ -v
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
sys.path.insert(0, str(ROOT))

from skills.skill_parser import PayslipParserSkill
from src.parser import parse_amount, parse_cents, is_payslip, detect_format


# ---------------------------------------------------------------------------
# Unit tests: numeric parsers
# ---------------------------------------------------------------------------

class TestParseAmount:
    def test_european_format(self):
        assert parse_amount("4.918,00") == pytest.approx(4918.0)

    def test_us_format(self):
        assert parse_amount("4,618.00") == pytest.approx(4618.0)

    def test_simple_no_thousands(self):
        assert parse_amount("238,85") == pytest.approx(238.85)

    def test_negative_suffix(self):
        assert parse_amount("40,00-") == pytest.approx(-40.0)

    def test_none_input(self):
        assert parse_amount(None) is None

    def test_empty_string(self):
        assert parse_amount("") is None


class TestParseCents:
    def test_no_decimal_separator(self):
        assert parse_cents("452700") == pytest.approx(4527.0)

    def test_space_separated_cents(self):
        assert parse_cents("3727 18") == pytest.approx(3727.18)

    def test_six_digit_with_space(self):
        assert parse_cents("210116") == pytest.approx(2101.16)

    def test_negative(self):
        assert parse_cents("94921-") == pytest.approx(-949.21)

    def test_none_input(self):
        assert parse_cents(None) is None


# ---------------------------------------------------------------------------
# Integration tests: sample files
# ---------------------------------------------------------------------------

@pytest.fixture
def format_b_text():
    return (SAMPLES / "sample_format_b_elce.md").read_text(encoding="utf-8")


@pytest.fixture
def format_a_text():
    return (SAMPLES / "sample_format_a_classic.md").read_text(encoding="utf-8")


class TestDetection:
    def test_format_b_is_payslip(self, format_b_text):
        assert is_payslip(format_b_text)

    def test_format_a_is_payslip(self, format_a_text):
        assert is_payslip(format_a_text)

    def test_format_b_detected(self, format_b_text):
        assert detect_format(format_b_text) == "B"

    def test_format_a_detected(self, format_a_text):
        assert detect_format(format_a_text) == "A"

    def test_random_text_not_payslip(self):
        assert not is_payslip("Hello World")


class TestFormatBParsing:
    """Expected values from sample_format_b_elce.md (John Doe, Jan 2025)."""

    @pytest.fixture
    def record(self, format_b_text):
        skill = PayslipParserSkill()
        return skill.execute(format_b_text, "sample_format_b_elce")

    def test_period(self, record):
        assert record["periodo"] == "2025-01"

    def test_anio_mes(self, record):
        assert record["anio"] == 2025
        assert record["mes"] == 1

    def test_salaire_brut(self, record):
        assert record["salaire_brut"] == pytest.approx(4000.0)

    def test_cotisations_salariales(self, record):
        assert record["cotisations_salariales"] == pytest.approx(1025.82)

    def test_cotisations_patronales(self, record):
        assert record["cotisations_patronales"] == pytest.approx(2252.82)

    def test_net_imposable(self, record):
        assert record["net_imposable"] == pytest.approx(3296.0)

    def test_impot_pas(self, record):
        assert record["impot_pas"] == pytest.approx(164.80)

    def test_net_avant_impot(self, record):
        assert record["net_avant_impot"] == pytest.approx(3049.18)

    def test_net_a_payer(self, record):
        assert record["net_a_payer"] == pytest.approx(2884.38)

    def test_formato(self, record):
        assert record["formato"] == "B"


class TestFormatAParsing:
    """Expected values from sample_format_a_classic.md (John Doe, Jan 2023)."""

    @pytest.fixture
    def record(self, format_a_text):
        skill = PayslipParserSkill()
        return skill.execute(format_a_text, "sample_format_a_classic")

    def test_period(self, record):
        assert record["periodo"] == "2023-01"

    def test_salaire_brut(self, record):
        assert record["salaire_brut"] == pytest.approx(4000.0)

    def test_cotisations_salariales(self, record):
        assert record["cotisations_salariales"] == pytest.approx(916.46)

    def test_cotisations_patronales(self, record):
        assert record["cotisations_patronales"] == pytest.approx(2252.82)

    def test_net_imposable(self, record):
        assert record["net_imposable"] == pytest.approx(3296.0)

    def test_impot_pas(self, record):
        assert record["impot_pas"] == pytest.approx(164.80)

    def test_net_avant_impot(self, record):
        assert record["net_avant_impot"] == pytest.approx(3049.18)

    def test_net_a_payer(self, record):
        assert record["net_a_payer"] == pytest.approx(3049.18 - 164.80)

    def test_formato(self, record):
        assert record["formato"] == "A"


class TestNonPayslipFiltering:
    def test_year_end_excluded(self):
        fake_year_end = "Year-End Compensation Statement\nSANCHEZ, JOHN\nFY 2024"
        assert not is_payslip(fake_year_end)

    def test_cdi_excluded(self):
        cdi_text = "CONTRAT A DUREE INDETERMINEE\nEntre l'employeur et le salarié..."
        assert not is_payslip(cdi_text)
