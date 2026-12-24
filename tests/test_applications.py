"""Tests for installed-application launcher search."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mist_shell.applications import (
    application_description,
    application_display_name,
    application_search_text,
    first_matching_application,
    matches_application,
)


class FakeAppInfo:
    def get_display_name(self):
        return "Document Viewer"

    def get_name(self):
        return "Evince"

    def get_generic_name(self):
        return "PDF document viewer"

    def get_description(self):
        return "View and print documents"

    def get_executable(self):
        return "evince"

    def get_keywords(self):
        return ["PDF", "paper", "read"]

    def get_categories(self):
        return "Graphics;Viewer;"


class ApplicationSearchTests(unittest.TestCase):
    def test_search_index_includes_desktop_app_metadata(self):
        text = application_search_text(FakeAppInfo())
        self.assertIn("document viewer", text)
        self.assertIn("view and print documents", text)
        self.assertIn("pdf", text)
        self.assertIn("evince", text)
        self.assertIn("graphics;viewer", text)

    def test_queries_match_name_description_executable_and_keywords(self):
        text = application_search_text(FakeAppInfo())
        for query in ("document", "print", "evince", "paper", "PDF read", "viewer"):
            with self.subTest(query=query):
                self.assertTrue(matches_application(text, query))

    def test_all_terms_must_match_and_matching_is_case_insensitive(self):
        text = application_search_text(FakeAppInfo())
        self.assertTrue(matches_application(text, "VIEWER DOCUMENT"))
        self.assertFalse(matches_application(text, "viewer spreadsheet"))
        self.assertTrue(matches_application(text, "  "))

    def test_first_matching_result_supports_enter_to_launch_and_ignores_empty_query(self):
        entries = ["calendar", "cafe document viewer", "terminal"]
        self.assertEqual(first_matching_application(entries, "café"), 1)
        self.assertEqual(first_matching_application(entries, "document VIEWER"), 1)
        self.assertIsNone(first_matching_application(entries, "missing"))
        self.assertIsNone(first_matching_application(entries, "  "))

    def test_search_matches_accented_names_with_or_without_diacritics(self):
        class LocalizedAppInfo:
            def get_display_name(self):
                return "Café Résumé"

            def get_keywords(self):
                return ["naïve", "Straße"]

        text = application_search_text(LocalizedAppInfo())
        for query in ("cafe resume", "Café Résumé", "naive", "STRASSE"):
            with self.subTest(query=query):
                self.assertTrue(matches_application(text, query))
        self.assertTrue(matches_application("Cafe\u0301", "café"))

    def test_broken_optional_metadata_does_not_break_launcher_search(self):
        class BrokenAppInfo:
            def get_display_name(self):
                raise RuntimeError("invalid desktop entry")

            def get_name(self):
                return "Safe app"

            def get_keywords(self):
                raise RuntimeError("invalid keyword list")

        self.assertEqual(application_search_text(BrokenAppInfo()), "safe app")

    def test_malformed_keyword_values_are_ignored_without_breaking_indexing(self):
        class StringKeywords:
            def get_name(self):
                return "Safe app"

            def get_keywords(self):
                return "not a keyword list"

        class FailingKeywords:
            def get_name(self):
                return "Another app"

            def get_keywords(self):
                class BrokenList(list):
                    def __iter__(self):
                        yield "partial"
                        raise RuntimeError("malformed keyword data")

                return BrokenList(["ignored"])

        self.assertEqual(application_search_text(StringKeywords()), "safe app")
        failing_text = application_search_text(FailingKeywords())
        self.assertIn("another app", failing_text)
        self.assertNotIn("partial", failing_text)

    def test_launcher_label_falls_back_when_display_name_is_broken(self):
        class BrokenName:
            def get_display_name(self):
                raise RuntimeError("invalid display name")

            def get_name(self):
                return "Safe app"

        self.assertEqual(application_display_name(BrokenName()), "Safe app")
        self.assertEqual(application_description(BrokenName()), "")

    def test_launcher_uses_stable_fallback_when_no_name_is_available(self):
        class NamelessApp:
            def get_display_name(self):
                return None

            def get_name(self):
                return "  "

            def get_id(self):
                return "org.example.App.desktop"

            def get_description(self):
                return 42

        self.assertEqual(application_display_name(NamelessApp()), "org.example.App.desktop")
        self.assertEqual(application_description(NamelessApp()), "")


if __name__ == "__main__":
    unittest.main()
