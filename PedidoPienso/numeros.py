"""Number helpers: spoken kilos, parsing, tolerant comparison and display formats."""

import math
import re

from PedidoPienso.matching import normalize


_UNIDAD_TONELADA = re.compile(r"\b(toneladas?|tn|tm|t)\b")


_UNIDAD_KILO = re.compile(r"\b(kilos?|kilogramos?|kg|kgs)\b")


def kilos_hablados(valor):
    """Kilos a partir de lo que dice el usuario, o None si no se entiende.

    «6000», «6.000», «seis mil», «5 toneladas», «5,5 t», «8 tn»,
    «dos toneladas y media», «media tonelada», «tonelada y media».
    Red de seguridad por si el LLM no convierte las unidades.
    """
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return valor
    texto = _texto(valor).lower()
    if not texto:
        return None
    # normalize() quita la puntuación: antes se resuelven los separadores.
    # «6.000» es punto de millares; «5,5» o «5.5» es decimal.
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
        return 1500 if media else 1000  # «tonelada y media», «tonelada»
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


# Un límite calculado con flotantes (p. ej. Prevista * 1.4) no debe rechazarse
# por un resto binario ínfimo. El ejemplo de la guía (25000, 25 %, 40 %) cae
# en 18750 y 35000 exactos; la tolerancia cubre el resto de porcentajes.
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
    """Convierte los kilos de una línea. None si no son un número finito."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace(" ", "")
        if not texto:
            return None
        # Una coma decimal («6000,5»). No se interpreta el punto de millares:
        # «6.000» sería 6 kg y lo rechazará el mínimo, no un código inventado.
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
    """Entero exacto, o None. «02» y 2 valen 2. Un bool no es un silo."""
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
    """Número finito de un campo de programa (Prevista, Real, desvíos)."""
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
