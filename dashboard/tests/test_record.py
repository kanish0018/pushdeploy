"""Tests for the record function.

boto3 is mocked, so no test touches real AWS. The tests check the
function's decisions: a finished build writes a record with the right
fields, a running build records its start time, and a missing setting
writes nothing at all.
"""

import os
import unittest
from pathlib import Path
from unittest import mock

# record.py lives one folder up from this file.
sys_path = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(sys_path))

import record  # noqa: E402

ENV = {
    "TABLE_NAME": "pushdeploy-deployments",
    "REPOSITORY": "owner/repo",
    "SITE_URL": "https://d123.cloudfront.net",
    "BRANCH": "main",
}

BUILD_ID = "arn:aws:codebuild:ap-south-1:123:build/pushdeploy-build:abc-123"
LOG_URL = (
    "https://console.aws.amazon.com/codebuild/home"
    "?region=ap-south-1#/builds/pushdeploy-build:abc-123/view/new"
)


def _event(status="SUCCEEDED", time="2026-12-02T14:00:00Z"):
    """A realistic CodeBuild build state change event."""
    return {
        "version": "0",
        "id": "evt-1",
        "detail-type": "CodeBuild Build State Change",
        "source": "aws.codebuild",
        "time": time,
        "detail": {
            "build-status": status,
            "project-name": "pushdeploy-build",
            "build-id": BUILD_ID,
            "additional-information": {
                "source-version": "abc1234567890",
                "build-number": 3,
                "logs": {"deep-link": LOG_URL},
            },
        },
    }


class RecordTests(unittest.TestCase):
    def _run(self, event, env=None, existing=None):
        """Call the handler with the DynamoDB table mocked."""
        mock_table = mock.MagicMock()
        mock_table.get_item.return_value = (
            {"Item": existing} if existing else {}
        )
        mock_resource = mock.MagicMock()
        mock_resource.Table.return_value = mock_table
        with mock.patch.dict(os.environ, env if env is not None else ENV):
            with mock.patch.object(
                record.boto3, "resource", return_value=mock_resource
            ):
                response = record.lambda_handler(event, None)
        return response, mock_table

    def test_succeeded_event_writes_record_with_right_fields(self):
        response, mock_table = self._run(_event("SUCCEEDED"))
        self.assertEqual(response["status"], "recorded")
        mock_table.put_item.assert_called_once()
        item = mock_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["build_id"], BUILD_ID)
        self.assertEqual(item["repository"], "owner/repo")
        self.assertEqual(item["commit"], "abc1234567890")
        self.assertEqual(item["branch"], "main")
        self.assertEqual(item["status"], "SUCCEEDED")
        self.assertEqual(item["finished_at"], "2026-12-02T14:00:00Z")
        self.assertEqual(item["log_url"], LOG_URL)
        self.assertEqual(item["site_url"], "https://d123.cloudfront.net")
        self.assertEqual(
            item["preview_url"], "https://d123.cloudfront.net/previews/abc1234"
        )

    def test_failed_event_writes_failed_record(self):
        response, mock_table = self._run(_event("FAILED"))
        self.assertEqual(response["status"], "recorded")
        item = mock_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["status"], "FAILED")
        self.assertEqual(item["finished_at"], "2026-12-02T14:00:00Z")

    def test_in_progress_sets_started_at_and_no_finished_at(self):
        response, mock_table = self._run(
            _event("IN_PROGRESS", time="2026-12-02T13:58:00Z")
        )
        self.assertEqual(response["status"], "recorded")
        item = mock_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["status"], "IN_PROGRESS")
        self.assertEqual(item["started_at"], "2026-12-02T13:58:00Z")
        self.assertEqual(item["finished_at"], "")

    def test_finish_keeps_the_start_time_from_the_earlier_event(self):
        existing = {
            "build_id": BUILD_ID,
            "status": "IN_PROGRESS",
            "started_at": "2026-12-02T13:58:00Z",
            "finished_at": "",
        }
        response, mock_table = self._run(_event("SUCCEEDED"), existing=existing)
        self.assertEqual(response["status"], "recorded")
        item = mock_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["started_at"], "2026-12-02T13:58:00Z")
        self.assertEqual(item["finished_at"], "2026-12-02T14:00:00Z")

    def test_missing_table_name_writes_nothing(self):
        env = {key: value for key, value in ENV.items() if key != "TABLE_NAME"}
        response, mock_table = self._run(_event("SUCCEEDED"), env=env)
        self.assertEqual(response["status"], "error")
        mock_table.put_item.assert_not_called()

    def test_missing_site_url_writes_nothing(self):
        env = {key: value for key, value in ENV.items() if key != "SITE_URL"}
        response, mock_table = self._run(_event("SUCCEEDED"), env=env)
        self.assertEqual(response["status"], "error")
        mock_table.put_item.assert_not_called()

    def test_empty_commit_means_no_preview_url(self):
        event = _event("SUCCEEDED")
        event["detail"]["additional-information"]["source-version"] = ""
        response, mock_table = self._run(event)
        self.assertEqual(response["status"], "recorded")
        item = mock_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["commit"], "")
        self.assertEqual(item["preview_url"], "")


if __name__ == "__main__":
    unittest.main()
