"""Search helpers for installed desktop applications."""

from __future__ import annotations

from typing import Any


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
        except Exception:
            keywords = None
        if keywords:
            values.extend(word for word in keywords if isinstance(word, str) and word.strip())

    return " ".join(values).casefold()


def matches_application(search_text: str, query: str) -> bool:
    """Match each query term against the application's indexed metadata."""
    terms = query.casefold().split()
    return not terms or all(term in search_text for term in terms)
