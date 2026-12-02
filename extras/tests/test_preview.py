"""Tests for the preview helpers.

No AWS calls at all — these are pure functions — so no mocks are
needed. The tests check the shapes: the path, the URL, and the
edge cases (short commit, trailing slash, empty commit).
"""

import sys
import unittest
from pathlib import Path

# preview.py lives one folder up from this file.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import preview  # noqa: E402


class PreviewTests(unittest.TestCase):
    def test_preview_path_uses_first_seven_chars(self):
        self.assertEqual(
            preview.preview_path("abc1234567890"), "previews/abc1234"
        )

    def test_preview_path_keeps_a_short_commit_whole(self):
        self.assertEqual(preview.preview_path("abc"), "previews/abc")

    def test_preview_url_joins_site_and_path(self):
        self.assertEqual(
            preview.preview_url("https://d123.cloudfront.net", "abc1234567890"),
            "https://d123.cloudfront.net/previews/abc1234",
        )

    def test_preview_url_ignores_a_trailing_slash(self):
        self.assertEqual(
            preview.preview_url("https://d123.cloudfront.net/", "abc1234567890"),
            "https://d123.cloudfront.net/previews/abc1234",
        )

    def test_preview_url_is_empty_without_a_commit(self):
        self.assertEqual(
            preview.preview_url("https://d123.cloudfront.net", ""), ""
        )


if __name__ == "__main__":
    unittest.main()
