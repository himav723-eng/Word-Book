"""Keyword / category filtering, sorting and pagination."""
from __future__ import annotations

from datetime import date


def filter_records(records, keyword="", categories=None, status=None, source=None,
                   date_from: date | None = None, date_to: date | None = None):
    kw = (keyword or "").strip().lower()
    out = []
    for r in records:
        if categories and r.category not in categories:
            continue
        if status and r.status != status:
            continue
        if source and r.source != source:
            continue
        day = r.timestamp.date()
        if date_from and day < date_from:
            continue
        if date_to and day > date_to:
            continue
        if kw:
            haystack = " ".join([r.word, r.category, r.definition, r.example, " ".join(r.synonyms)]).lower()
            if kw not in haystack:
                continue
        out.append(r)
    return out


SORT_KEYS = {
    "Newest first": (lambda r: r.looked_up_at, True),
    "Oldest first": (lambda r: r.looked_up_at, False),
    "Word A-Z": (lambda r: r.word, False),
    "Word Z-A": (lambda r: r.word, True),
    "Category": (lambda r: (r.category, r.word), False),
}


def sort_records(records, order="Newest first"):
    key, reverse = SORT_KEYS.get(order, SORT_KEYS["Newest first"])
    return sorted(records, key=key, reverse=reverse)


def paginate(items, page: int, page_size: int):
    """Return (page_items, total_pages, clamped_page); pages are 1-based."""
    page_size = max(1, page_size)
    total_pages = max(1, -(-len(items) // page_size))
    page = min(max(1, page), total_pages)
    start = (page - 1) * page_size
    return items[start:start + page_size], total_pages, page


def categories_in(records) -> list:
    return sorted({r.category for r in records})
