"""Fase T (Transformar): parseo de los .md de nominas a un diccionario por mes.

Soporta dos plantillas de ELC:
  - Formato B ("ELCE" nuevo, ~sep-2024 en adelante): tabla resumen limpia con
    numeros europeos ("8.632,00") y cabecera "Mois/annee paie : MM/AAAA".
  - Formato A ("BULLETIN DE PAIE" clasico, 2022 -> ~ago-2024): la extraccion de
    texto pierde los separadores decimales; los importes aparecen como enteros
    con los centimos pegados o separados por espacio ("452700" = 4527,00;
    "3727 18" = 3727,18).

Campos extraidos (mismo esquema para ambos formatos):
  periodo, anio, mes, fecha, salaire_brut, cotisations_salariales,
  cotisations_patronales, net_imposable, impot_pas, net_avant_impot,
  net_a_payer, formato, archivo
"""

from __future__ import annotations

import logging
import re
from datetime import date

logger = logging.getLogger(__name__)

# Meses en frances (mayusculas, con y sin acentos) -> numero de mes.
MESES_FR = {
    "JANVIER": 1, "FEVRIER": 2, "FÉVRIER": 2, "MARS": 3, "AVRIL": 4,
    "MAI": 5, "JUIN": 6, "JUILLET": 7, "AOUT": 8, "AOÛT": 8,
    "SEPTEMBRE": 9, "OCTOBRE": 10, "NOVEMBRE": 11,
    "DECEMBRE": 12, "DÉCEMBRE": 12,
}
_MESES_RE = "|".join(MESES_FR)

# Importe del Formato B: digitos contiguos con separador decimal (europeo o US).
# Ej: "4.918,00", "4,618.00", "238,85", "140.67". No incluye espacios para no
# saltar entre columnas de la tabla resumen.
AMOUNT = r"(\d[\d.,]*[.,]\d{2})"

# ---------------------------------------------------------------------------
# Limpieza numerica
# ---------------------------------------------------------------------------

def parse_amount(raw: str | None) -> float | None:
    """Convierte un importe del Formato B a float, detectando el locale.

    Soporta formato europeo ("8.632,00") y estadounidense ("4,618.00"): el
    separador decimal es el ultimo simbolo ('.' o ',') que aparece; el otro es
    separador de millares. Un guion (final o inicial) indica negativo.
    """
    if raw is None:
        return None
    s = raw.strip().replace(" ", "")
    negative = s.startswith("-") or s.endswith("-")
    s = s.replace("-", "").replace(" ", "").replace(" ", "")
    if not s:
        return None
    last_comma, last_dot = s.rfind(","), s.rfind(".")
    if last_comma == -1 and last_dot == -1:
        cleaned = s
    else:
        dec_sep = "," if last_comma > last_dot else "."
        thou_sep = "." if dec_sep == "," else ","
        cleaned = s.replace(thou_sep, "").replace(dec_sep, ".")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return -value if negative else value


def parse_cents(raw: str | None) -> float | None:
    """Convierte un importe del Formato A a float.

    El texto extraido pierde el separador decimal: los dos ultimos digitos son
    siempre los centimos. Ejemplos: "452700" -> 4527.00, "3727 18" -> 3727.18,
    "210116" -> 2101.16. Un guion final indica negativo.
    """
    if raw is None:
        return None
    negative = raw.strip().endswith("-")
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None
    value = int(digits) / 100.0
    return -value if negative else value


def _search(pattern: str, text: str, flags: int = 0) -> str | None:
    """Devuelve el primer grupo capturado o None."""
    m = re.search(pattern, text, flags)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Deteccion de formato
# ---------------------------------------------------------------------------

def is_payslip(text: str) -> bool:
    """True si el documento es una ficha de pago (excluye Year-End, CDI, etc.)."""
    return "BULLETIN DE PAIE" in text.upper()


def detect_format(text: str) -> str | None:
    """Devuelve 'B' (ELCE nuevo), 'A' (clasico) o None."""
    if "Mois/année paie" in text or "Mois/annee paie" in text:
        return "B"
    if "PERIODE D'EMPLOI" in text or "REMUNERATION BRUTE" in text:
        return "A"
    return None


# ---------------------------------------------------------------------------
# Parsers por formato
# ---------------------------------------------------------------------------

def _parse_format_b(text: str) -> dict:
    """Parsea el Formato B (ELCE nuevo). Prefiere la tabla resumen (pag. 2)."""
    row: dict = {}

    m = re.search(r"Mois/ann[eé]e paie\s*:\s*(\d{2})/(\d{4})", text)
    if m:
        row["mes"] = int(m.group(1))
        row["anio"] = int(m.group(2))

    # Tabla resumen: "  Brut   4.918,00   9.836,00 ...". Tomamos la columna Mois
    # (primer importe contiguo tras la etiqueta).
    row["salaire_brut"] = parse_amount(
        _search(rf"^\s*Brut\s+{AMOUNT}", text, re.MULTILINE)
        or _search(rf"Total Brut\s+\*+\s+\*+\s+{AMOUNT}", text)
    )
    row["cotisations_salariales"] = parse_amount(
        _search(rf"Ch\.Sal\.\s+{AMOUNT}", text, re.MULTILINE))
    row["cotisations_patronales"] = parse_amount(
        _search(rf"Ch\.Pat\.\s+{AMOUNT}", text, re.MULTILINE))
    row["net_imposable"] = parse_amount(
        _search(rf"^\s*Imposable\s+{AMOUNT}", text, re.MULTILINE)
        or _search(rf"/550\s+Net imposable\s+\*+\s+\*+\s+{AMOUNT}", text)
    )
    # PAS: la tabla resumen es fiable. El fallback toma el ULTIMO importe de la
    # linea "...prelevé à la source MM/YY  <base>  <taux>  <PAS>".
    row["impot_pas"] = parse_amount(
        _search(rf"^\s*PAS\s+{AMOUNT}", text, re.MULTILINE)
        or _search(rf"pr[ée]lev[eé] [aà] la source.*?{AMOUNT}\s*$", text, re.MULTILINE)
    )
    row["net_avant_impot"] = parse_amount(
        _search(rf"NET A PAYER AVANT IMPOT SUR LE REVENU\s+{AMOUNT}", text))
    row["net_a_payer"] = parse_amount(
        _search(rf"Paiement le:\s*\d{{2}}\.\d{{2}}\.\d{{4}}\s+{AMOUNT}", text))
    return row


def _parse_format_a(text: str) -> dict:
    """Parsea el Formato A (clasico). Usa parse_cents (2 ultimos digitos = cts)."""
    row: dict = {}

    # MarkItDown separa la etiqueta de la fecha; ademas el periodo, fin de
    # periodo y fecha de pago comparten mes/anio. Tomamos la 1a fecha
    # "DD MOIS_FR AAAA" que aparezca (todas son el mismo mes).
    m = re.search(rf"\b\d{{1,2}}\s+({_MESES_RE})\s+(\d{{4}})", text)
    if m:
        row["mes"] = MESES_FR.get(m.group(1).upper())
        row["anio"] = int(m.group(2))

    # Lineas de totales con lider de puntos: "...407693" (centimos pegados).
    row["salaire_brut"] = parse_cents(
        _search(r"REMUNERATION BRUTE\.\(1\)\.{2,}(\d+-?)", text))
    row["cotisations_salariales"] = _abs(parse_cents(
        _search(r"COTISAT\.SALARIALES\.\(2\)\.{2,}(\d+-?)", text)))
    row["cotisations_patronales"] = _abs(parse_cents(
        _search(r"COTISAT\.PATRONALES\.{2,}(\d+-?)", text)))

    # Caja inferior "REVENUS EN EUROS" (renderizada como celdas de tabla):
    # "| NET FISCAL | | 3356 39 | | 6713 60 |". Capturamos el valor del mes
    # (numero + espacio + 2 digitos de centimos).
    row["net_imposable"] = parse_cents(
        _search(r"NET FISCAL[\s|]+(\d+\s+\d{2})", text))
    row["impot_pas"] = parse_cents(
        _search(r"PRELEVEMENT A LA SOURCE[\s|]+(\d+\s+\d{2})", text))
    row["net_avant_impot"] = parse_cents(
        _search(r"NET A PAYER AVANT IMPOT SUR LE REVENU[\s|]+(\d+\s+\d{2})", text))

    # El neto pagado en banco (caja VIREMENT) es fragil de anclar; se calcula de
    # forma robusta como net_avant_impot - PAS (relacion valida en ambos formatos).
    if row.get("net_avant_impot") is not None and row.get("impot_pas") is not None:
        row["net_a_payer"] = round(row["net_avant_impot"] - row["impot_pas"], 2)
    else:
        row["net_a_payer"] = None
    return row


def _abs(value: float | None) -> float | None:
    return abs(value) if value is not None else None


# ---------------------------------------------------------------------------
# API publica
# ---------------------------------------------------------------------------

def parse_md(text: str, source_name: str) -> dict | None:
    """Parsea el texto de un .md de nomina a un diccionario de campos.

    Devuelve None si el documento no es una ficha de pago.
    """
    if not is_payslip(text):
        logger.info("Omitido (no es nomina): %s", source_name)
        return None

    fmt = detect_format(text)
    if fmt == "B":
        row = _parse_format_b(text)
    elif fmt == "A":
        row = _parse_format_a(text)
    else:
        logger.warning("Formato no reconocido: %s", source_name)
        return None

    row["formato"] = fmt
    row["archivo"] = source_name

    # Periodo y fecha (primer dia del mes) para ordenar cronologicamente.
    anio, mes = row.get("anio"), row.get("mes")
    if anio and mes:
        row["periodo"] = f"{anio:04d}-{mes:02d}"
        row["fecha"] = date(anio, mes, 1)
    else:
        row["periodo"] = None
        row["fecha"] = None
        logger.warning("No se pudo extraer el periodo de %s", source_name)

    _validate(row, source_name)
    return row


def _validate(row: dict, source_name: str) -> None:
    """Validacion ligera no bloqueante: avisa de campos faltantes o incoherentes."""
    clave = ("salaire_brut", "net_imposable", "impot_pas", "net_a_payer")
    faltan = [c for c in clave if row.get(c) is None]
    if faltan:
        logger.warning("%s: campos sin valor -> %s", source_name, ", ".join(faltan))

    ni, pas, net = row.get("net_imposable"), row.get("impot_pas"), row.get("net_a_payer")
    if None not in (ni, pas, net):
        # net_a_payer ~ net_imposable - pas (+/- indemnizaciones no sujetas).
        if abs((ni - pas) - net) > 250:
            logger.warning(
                "%s: posible incoherencia (imposable %.2f - pas %.2f vs neto %.2f)",
                source_name, ni, pas, net,
            )
