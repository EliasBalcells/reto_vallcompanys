"""Helpers to list reminders and pick one to cancel."""
from .constants import FETCH_LIMIT, MAX_LISTED, ORDINALS
from .datetime_utils import format_date, format_time, parse_date, parse_time, split_iso
from .text_utils import as_text, normalize_phrase


def fetch_active(brain_api, limit):
    """Active reminders from brain, sorted by scheduled time."""
    response = brain_api["list_reminders"](include_closed=False, limit=limit)
    items = [r for r in (response or {}).get("reminders", []) if isinstance(r, dict)]
    items.sort(key=lambda r: str(r.get("scheduled_at") or ""))
    return items


def label(item):
    date_text, time_text = split_iso(item.get("scheduled_at"))
    when = f"{date_text} {time_text}".strip()
    text = as_text(item.get("text"))
    return f"{when} {text}".strip() if text else f"{when} (alarma)"


def numbered(items):
    return "; ".join(f"{i}) {label(r)}" for i, r in enumerate(items, 1))


def candidate_refs(items):
    """Compact references stored in the state so the user can answer 'the second one'."""
    return [{"id": str(r.get("reminder_id")), "label": label(r)} for r in items[:MAX_LISTED]]


def pick_by_ordinal(text, candidates):
    """Resolve short answers like 'el segundo', '2' or 'el último'."""
    words = normalize_phrase(text).split()
    if not words or len(words) > 4:  # long sentences are filters, not ordinals
        return None
    for word in words:
        number = ORDINALS.get(word) or (int(word) if word.isdigit() else None)
        if number == -1:
            return candidates[-1] if candidates else None
        if number and 1 <= number <= len(candidates):
            return candidates[number - 1]
    return None


def filter_by_fields(candidates, reminder):
    """Match candidates by the date/time/text the user mentioned.

    Returns None when the user gave no criteria, otherwise the matching list.
    """
    date_value = parse_date(reminder.get("Fecha"))
    time_value = parse_time(reminder.get("Hora"))
    wanted_text = normalize_phrase(reminder.get("Texto"))
    if not (date_value or time_value or wanted_text):
        return None

    matches = []
    for item in candidates:
        item_date, item_time = split_iso(item.get("scheduled_at"))
        if date_value and item_date != format_date(date_value):
            continue
        if time_value and item_time != format_time(time_value):
            continue
        if wanted_text and wanted_text not in normalize_phrase(item.get("text")):
            continue
        matches.append(item)
    return matches


def find_target(items, previous_candidates, user_text, criteria):
    """Pick the reminder the user means among `items`.

    Returns (target, matches). `target` is set when exactly one reminder fits;
    otherwise `matches` is the ambiguous/empty match list, or None when the user
    gave no criteria at all.
    """
    candidates = items
    if previous_candidates:
        # The user saw a numbered list: "the second one" refers to it.
        by_id = {str(r.get("reminder_id")): r for r in items}
        listed = [by_id[c["id"]] for c in previous_candidates if c.get("id") in by_id]
        target = pick_by_ordinal(user_text, listed)
        if target is not None:
            return target, None
        candidates = listed or items

    matches = filter_by_fields(candidates, criteria)
    if matches is not None and len(matches) == 1:
        return matches[0], matches
    if matches is None and len(candidates) == 1:
        return candidates[0], None
    return None, matches


def has_reminder_at(brain_api, fecha, hora):
    """True if an active reminder already exists at that date and time."""
    items = fetch_active(brain_api, FETCH_LIMIT)
    return any(split_iso(r.get("scheduled_at")) == (fecha, hora) for r in items)
