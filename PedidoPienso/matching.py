"""Resolucion de nombres y numeros hablados a codigos oficiales."""

import difflib
import re
import unicodedata


_ONES = {
    "cero": 0, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4,
    "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
    "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14,
    "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18,
    "diecinueve": 19, "veinte": 20,
}
_TENS = {
    "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60,
    "setenta": 70, "ochenta": 80, "noventa": 90,
}
_TWENTIES = {
    "veintiuno": 21, "veintidos": 22, "veintitres": 23,
    "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26,
    "veintisiete": 27, "veintiocho": 28, "veintinueve": 29,
}
_FILLER = {"granja", "la", "el", "de", "del", "pienso", "silo", "numero", "n", "en"}


def normalize(text):
    """Normaliza texto: minusculas, sin acentos, espacios y numeros."""
    if text is None:
        return ""
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^\w\s-]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()

    words = text.split()
    joined = text
    for word, number in sorted(_TWENTIES.items(), key=lambda item: len(item[0]), reverse=True):
        joined = re.sub(r"\b" + re.escape(word) + r"\b", str(number), joined)
    for tens_word, tens in sorted(_TENS.items(), key=lambda item: len(item[0]), reverse=True):
        pattern = r"\b" + tens_word + r"\s+y\s+(uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)\b"
        joined = re.sub(pattern, lambda m: str(tens + _ONES[m.group(1)]), joined)
        joined = re.sub(r"\b" + tens_word + r"\b", str(tens), joined)
    for word, number in sorted(_ONES.items(), key=lambda item: len(item[0]), reverse=True):
        joined = re.sub(r"\b" + re.escape(word) + r"\b", str(number), joined)
    return re.sub(r"\s+", " ", joined).strip()


def _stripped(text):
    words = normalize(text).split()
    return " ".join(word for word in words if word not in _FILLER)


def _compact(text):
    return re.sub(r"[^a-z0-9]", "", normalize(text))


def _digits(text):
    match = re.search(r"\d+", normalize(text))
    return match.group(0) if match else ""


def _numeric_code(text):
    numbers = re.findall(r"\d+", normalize(text))
    if not numbers:
        return None
    return str(int(numbers[-1]))


def _score(query, candidates):
    query = _stripped(query)
    if not query:
        return 0.0
    best = 0.0
    query_tokens = set(query.split())
    for candidate in candidates:
        name = _stripped(candidate)
        if not name:
            continue
        ratio = difflib.SequenceMatcher(None, query, name).ratio()
        candidate_tokens = set(name.split())
        containment = (
            len(query_tokens & candidate_tokens) / max(1, len(query_tokens))
            if query_tokens
            else 0.0
        )
        if query_tokens and query_tokens.issubset(candidate_tokens):
            containment = 1.0
        best = max(best, ratio, containment)
    return best


def _response(status, value=None, candidates=None):
    result = {"status": status, "candidates": candidates or []}
    if status == "ok":
        result["value"] = value
    else:
        result["value"] = None
    return result


def _resolve(query, items, code_key, name_key=None, numeric=False):
    if query is None or not str(query).strip():
        return _response("none")
    if not items:
        return _response("none")

    query_norm = normalize(query)
    query_compact = _compact(query_norm)
    scores = []

    for item in items:
        code = str(item[code_key])
        code_norm = normalize(code)
        code_compact = _compact(code)
        exact = False
        if numeric:
            text_number = _numeric_code(query_norm)
            code_number = str(int(re.sub(r"\D", "", code) or 0))
            exact = text_number is not None and text_number == code_number
        else:
            exact = bool(query_compact) and (
                query_compact == code_compact
                or query_compact == re.sub(r"[^a-z0-9]", "", code_compact)
            )

        if exact:
            return _response("ok", code)

        names = [code_norm]
        if name_key and item.get(name_key):
            names.append(normalize(item[name_key]))
        names.append(code_norm + " " + normalize(item.get(name_key, "")))

        score = _score(query_norm, names)
        scores.append((score, code))

    scores.sort(key=lambda pair: pair[0], reverse=True)
    if not scores:
        return _response("none")
    best_score = scores[0][0]
    second_score = scores[1][0] if len(scores) > 1 else 0.0
    if best_score >= 0.80 and (best_score - second_score) >= 0.10:
        return _response("ok", scores[0][1])

    possible = [code for score, code in scores if score >= 0.60]
    possible = list(dict.fromkeys(possible))[:5]
    if possible:
        return _response("ambiguous", candidates=possible)
    return _response("none")


def match_granja(texto, farms):
    """Resuelve una granja por codigo, numero hablado o nombre."""
    return _resolve(texto, farms, "Granja", "Nombre", numeric=True)


def match_pienso(texto, piensos):
    """Resuelve un pienso por codigo, descripcion o digitos compartidos."""
    if texto is None or not str(texto).strip() or not piensos:
        return _response("none")

    query_norm = normalize(texto)
    query_compact = _compact(query_norm)
    query_digits = _digits(query_norm)

    for item in piensos:
        code = str(item["Pienso"])
        if query_compact == _compact(code):
            return _response("ok", code)

    if query_digits:
        digit_matches = []
        for item in piensos:
            code = str(item["Pienso"])
            code_digits = re.sub(r"\D", "", code)
            if code_digits and int(code_digits) == int(query_digits) and code not in digit_matches:
                digit_matches.append(code)  # el catálogo repite códigos: sin duplicados
        residual = _stripped(re.sub(r"\d+", " ", query_norm))
        if residual:
            matching_items = [
                item for item in piensos
                if str(item["Pienso"]) in digit_matches
            ]
            result = _resolve(residual, matching_items, "Pienso", "Descripcion")
            if result["status"] == "ok":
                return result
        if len(digit_matches) > 1:
            return _response("ambiguous", candidates=digit_matches[:5])
        if len(digit_matches) == 1:
            return _response("ok", digit_matches[0])

    return _resolve(texto, piensos, "Pienso", "Descripcion")


def match_silo(texto, silos):
    """Resuelve un silo entero por su numero oficial."""
    return _resolve(texto, silos, "Silo", numeric=True)
