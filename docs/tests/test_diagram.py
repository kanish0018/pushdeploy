"""Tests for the architecture diagram.

No AWS calls at all. The tests check the diagram is a valid SVG with
the expected labels, and the generator script reproduces the committed
diagram byte for byte.
"""

import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

# This file lives in docs/tests/; the repo root is three levels up.
REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS = REPO_ROOT / "docs"
SVG = DOCS / "architecture.svg"
GENERATOR = DOCS / "make-architecture-diagram.py"
README = REPO_ROOT / "README.md"

# Every box and note the diagram must show. If one is missing, the
# diagram no longer tells the whole story.
EXPECTED_LABELS = [
    "GitHub",
    "Webhook",
    "API Gateway",
    "Lambda",
    "CodeBuild",
    "S3",
    "CloudFront",
    "Visitor",
    "EventBridge",
    "Record Lambda",
    "DynamoDB",
    "API Lambda",
    "Dashboard",
    "Route 53",
    "previews/",
]


class DiagramTests(unittest.TestCase):
    def test_svg_exists_and_is_valid_xml(self):
        self.assertTrue(SVG.is_file(), f"{SVG} is missing")
        tree = ET.parse(SVG)
        self.assertEqual(tree.getroot().tag, "{http://www.w3.org/2000/svg}svg")

    def test_svg_is_1280_by_720(self):
        root = ET.parse(SVG).getroot()
        self.assertEqual(root.get("width"), "1280")
        self.assertEqual(root.get("height"), "720")

    def test_svg_contains_every_label(self):
        text = SVG.read_text(encoding="utf-8")
        for label in EXPECTED_LABELS:
            with self.subTest(label=label):
                self.assertIn(label, text)

    def test_generator_reproduces_the_committed_diagram(self):
        """Re-running the generator must produce exactly the file
        that is committed — otherwise the diagram and its script
        have drifted apart."""
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "architecture.svg"
            result = subprocess.run(
                [sys.executable, str(GENERATOR), str(output)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                output.read_bytes(),
                SVG.read_bytes(),
                "generator output differs from the committed SVG; "
                "re-run the generator and commit the result",
            )

    def test_readme_links_diagram_and_shipping_note(self):
        text = README.read_text(encoding="utf-8")
        self.assertIn("docs/architecture.svg", text)
        self.assertIn("docs/08-shipping.md", text)


if __name__ == "__main__":
    unittest.main()
