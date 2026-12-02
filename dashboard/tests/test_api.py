"""Tests for the deployments API.

boto3 is mocked, so no test touches real AWS. The tests check the
API's decisions: the newest deployments come first, the list is
capped at 20, and an empty table returns an empty list.
"""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

# api.py lives one folder up from this file.
sys_path = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(sys_path))

import api  # noqa: E402

ENV = {"TABLE_NAME": "pushdeploy-deployments"}


def _item(build_id, started_at, status="SUCCEEDED"):
    return {
        "build_id": build_id,
        "repository": "owner/repo",
        "commit": "abc1234567890",
        "branch": "main",
        "status": status,
        "started_at": started_at,
        "finished_at": started_at,
        "log_url": "https://example.com/logs",
        "site_url": "https://d123.cloudfront.net",
        "preview_url": "https://d123.cloudfront.net/previews/abc1234",
    }


class ApiTests(unittest.TestCase):
    def _run(self, items, env=None):
        """Call the handler with the DynamoDB table mocked."""
        mock_table = mock.MagicMock()
        mock_table.scan.return_value = {"Items": list(items)}
        mock_resource = mock.MagicMock()
        mock_resource.Table.return_value = mock_table
        with mock.patch.dict(os.environ, env if env is not None else ENV):
            with mock.patch.object(
                api.boto3, "resource", return_value=mock_resource
            ):
                response = api.lambda_handler({}, None)
        return response

    def test_returns_newest_first(self):
        items = [
            _item("build-1", "2026-12-02T14:00:00Z"),
            _item("build-2", "2026-12-02T15:00:00Z"),
            _item("build-3", "2026-12-02T13:00:00Z"),
        ]
        response = self._run(items)
        self.assertEqual(response["statusCode"], 200)
        deployments = json.loads(response["body"])["deployments"]
        self.assertEqual(
            [item["build_id"] for item in deployments],
            ["build-2", "build-1", "build-3"],
        )

    def test_caps_at_twenty(self):
        items = [
            _item(f"build-{n:02d}", f"2026-12-{n:02d}T10:00:00Z")
            for n in range(1, 26)
        ]
        response = self._run(items)
        deployments = json.loads(response["body"])["deployments"]
        self.assertEqual(len(deployments), 20)
        # The newest 20, so the oldest five are dropped.
        self.assertEqual(deployments[0]["build_id"], "build-25")
        self.assertEqual(deployments[-1]["build_id"], "build-06")

    def test_empty_table_returns_empty_list(self):
        response = self._run([])
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(json.loads(response["body"]), {"deployments": []})

    def test_missing_table_name_returns_500(self):
        response = self._run([], env={})
        self.assertEqual(response["statusCode"], 500)
        self.assertIn("TABLE_NAME", json.loads(response["body"])["error"])


if __name__ == "__main__":
    unittest.main()
