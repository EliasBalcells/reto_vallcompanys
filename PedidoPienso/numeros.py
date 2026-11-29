"""Number helpers: spoken kilos, parsing, tolerant comparison and display formats."""

import math
import re

from PedidoPienso.matching import normalize


_UNIDAD_TONELADA = re.compile(r"\b(toneladas?|tn|tm|t)\b")


_UNIDAD_KILO = re.compile(r"\b(kilos?|kilogramos?|kg|kgs)\b")


def kilos_hablados(valor):
    """Kilos from what the user says, or None if not understood.

    «6000», «6.000», «seis mil», «5 toneladas», «5,5 t», «8 tn»,
    «dos toneladas y media», «media tonelada», «tonelada y media».
    Safety net in case the LLM does not convert the units.
    """
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return valor
    texto = _texto(valor).lower()
    if not texto:
        return None
    # normalize() strips punctuation: resolve the separators first.
    # «6.000» is a thousands dot; «5,5» or «5.5» is a decimal.
    texto = re.sub(r"(\d)\.(\d{3})\b", r"\1\2", texto)
    texto = re.sub(r"(\d)[.,](\d)", r"\1xdecx\2", texto)
    t = normalize(texto).replace("xdecx", ".")
    factor = 1000 if _UNIDAD_TONELADA.search(t) else 1
    t = _UNIDAD_TONELADA.sub(" ", _UNIDAD_KILO.sub(" ", t))
    media = bool(re.search(r"\by media\b", t))
    t = re.sub(r"\by media\b", " ", t)
    if re.fullmatch(r"\s*(una?\s+)?media\s*", t):
        return 500 if factor == 1000 else None
    if factor == 1000 and not t.strip():
        return 1500 if media else 1000  # «tonelada y media», «tonelada» (one ton and a half / one ton)
    t = re.sub(r"\buna?\b", "1", t)
    t = re.sub(r"\s+", " ", t).strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?: (mil))?", t)
    if not m:
        return None
    numero = float(m.group(1))
    if m.group(2):
        numero *= 1000
    if media:
        numero += 0.5
    kilos = numero * factor
    return int(kilos) if float(kilos).is_integer() else kilos


# A limit computed with floats (e.g. Prevista * 1.4) must not be rejected for a
# tiny binary remainder. The guide's example (25000, 25 %, 40 %) lands on exactly
# 18750 and 35000; the tolerance covers the other percentages.
_TOLERANCIA_KG = 1e-6


def _menor(valor, limite):
    return valor < limite - _TOLERANCIA_KG


def _mayor(valor, limite):
    return valor > limite + _TOLERANCIA_KG


def _fmt_kg(valor):
    if abs(valor - round(valor)) < 0.05:
        return str(int(round(valor)))
    return f"{valor:.1f}".replace(".", ",")


def _kilos_salida(valor):
    redondeado = round(valor)
    if abs(valor - redondeado) < 1e-9:
        return int(redondeado)
    return round(valor, 4)


def _texto(valor):
    if valor is None:
        return ""
    return str(valor).strip()


def _es_numero(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _parse_kilos(valor):
    """Converts the kilos of a line. None if not a finite number."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace(" ", "")
        if not texto:
            return None
        # A decimal comma («6000,5»). The thousands dot is not interpreted:
        # «6.000» would be 6 kg and the minimum rejects it, not an invented code.
        if texto.count(",") == 1 and "." not in texto:
            texto = texto.replace(",", ".")
        try:
            numero = float(texto)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(numero):
        return None
    return numero


def _entero(valor):
    """Exact integer, or None. «02» and 2 both mean 2. A bool is not a silo."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        if not math.isfinite(valor) or abs(valor - round(valor)) >= 1e-9:
            return None
        return int(round(valor))
    texto = _texto(valor)
    if not texto:
        return None
    signo = ""
    if texto[0] in "+-":
        signo, texto = texto[0], texto[1:]
    if not texto.isdigit():
        return None
    return int(signo + texto)


def _numero(valor):
    """Finite number from a program field (Prevista, Real, deviations)."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace(" ", "")
        if texto.count(",") == 1 and "." not in texto:
            texto = texto.replace(",", ".")
        try:
            numero = float(texto)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(numero):
        return None
    return numero
