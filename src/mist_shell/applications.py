"""Search helpers for installed desktop applications."""

from __future__ import annotations

import unicodedata
from typing import Any


def _search_fold(value: str) -> str:
    """Normalize case and diacritics so localized names match common typing."""
    decomposed = unicodedata.normalize("NFKD", value).casefold()
    return "".join(
        character
        for character in decomposed
        if not unicodedata.category(character).startswith("M")
    )


def application_display_name(app: Any) -> str:
    """Return a usable launcher label even when desktop metadata is broken."""
    for attribute in ("get_display_name", "get_name", "get_id"):
        getter = getattr(app, attribute, None)
        if not callable(getter):
            continue
        try:
            value = getter()
        except Exception:
            continue
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "Unknown application"


def application_description(app: Any) -> str:
    """Return optional descriptive text without trusting malformed app metadata."""
    getter = getattr(app, "get_description", None)
    if not callable(getter):
        return ""
    try:
        value = getter()
    except Exception:
        return ""
    return value.strip() if isinstance(value, str) else ""


def application_search_text(app: Any) -> str:
    """Build a case-insensitive search index from public app metadata."""
    values: list[str] = []
    for attribute in (
        "get_display_name", "get_name", "get_generic_name", "get_description",
        "get_executable", "get_categories",
    ):
        getter = getattr(app, attribute, None)
        if not callable(getter):
            continue
        try:
            value = getter()
        except Exception:  # A broken desktop entry should not break the launcher.
            continue
        if isinstance(value, str) and value.strip():
            values.append(value)

    keywords_getter = getattr(app, "get_keywords", None)
    if callable(keywords_getter):
        try:
            keywords = keywords_getter()
            keyword_values = (
                [word for word in keywords if isinstance(word, str) and word.strip()]
                if isinstance(keywords, (list, tuple))
                else []
            )
        except Exception:
            # Ignore malformed or non-iterable optional keyword metadata.
            keyword_values = []
        values.extend(keyword_values)

    return _search_fold(" ".join(values))


def matches_application(search_text: str, query: str) -> bool:
    """Match each query term against the application's indexed metadata."""
    normalized_text = _search_fold(search_text)
    terms = _search_fold(query).split()
    return not terms or all(term in normalized_text for term in terms)


def first_matching_application(search_texts: list[str], query: str) -> int | None:
    """Return the first matching index for Enter-to-launch keyboard navigation."""
    if not query.strip():
        return None
    return next(
        (index for index, text in enumerate(search_texts) if matches_application(text, query)),
        None,
    )
