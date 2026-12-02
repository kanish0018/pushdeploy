"""Tests for the rollback command.

boto3 is mocked throughout, so no test touches real AWS. The tests
check the command's decisions: a snapshot is copied back to the
root, live files the snapshot does not have are removed, a missing
snapshot stops before changing anything, and a dry run makes zero
AWS calls.
"""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# rollback.py lives one folder up from this file.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import rollback  # noqa: E402

SNAPSHOT_KEYS = [
    "previews/abc1234/index.html",
    "previews/abc1234/styles.css",
]
# The live site: the same two files, plus one that was added later.
LIVE_KEYS = ["index.html", "styles.css", "old.html"]


def _mock_s3(snapshot_keys, live_keys):
    """A fake S3 client whose paginator returns the given keys."""
    s3 = mock.MagicMock()

    def paginate(Bucket=None, Prefix=None):
        if Prefix.startswith("previews/"):
            keys = snapshot_keys
        else:
            keys = live_keys
        if not keys:
            return [{}]
        return [{"Contents": [{"Key": key} for key in keys]}]

    paginator = mock.MagicMock()
    paginator.paginate.side_effect = paginate
    s3.get_paginator.return_value = paginator
    return s3


def _mock_cloudfront():
    cloudfront = mock.MagicMock()
    cloudfront.create_invalidation.return_value = {
        "Invalidation": {"Id": "INV1"}
    }
    return cloudfront


class RollbackTests(unittest.TestCase):
    def _clients(self, snapshot_keys=SNAPSHOT_KEYS, live_keys=LIVE_KEYS):
        return _mock_s3(snapshot_keys, live_keys), _mock_cloudfront()

    def _patch_boto(self, s3, cloudfront):
        """Make boto3.client return our mocks instead of real AWS clients."""

        def fake_client(service, **kwargs):
            return {"s3": s3, "cloudfront": cloudfront}[service]

        return mock.patch.object(rollback.boto3, "client", side_effect=fake_client)

    def test_dry_run_makes_zero_aws_calls(self):
        with mock.patch.object(rollback.boto3, "client") as mock_client:
            output = io.StringIO()
            with redirect_stdout(output):
                summary = rollback.rollback(
                    "my-bucket", "abc1234", distribution_id="E123", dry_run=True
                )
            mock_client.assert_not_called()
        self.assertTrue(summary["dry_run"])
        text = output.getvalue()
        self.assertIn("previews/abc1234/", text)
        self.assertIn("Nothing was sent to AWS.", text)

    def test_rollback_copies_snapshot_to_root_and_removes_stale_files(self):
        s3, cloudfront = self._clients()
        with self._patch_boto(s3, cloudfront):
            summary = rollback.rollback(
                "my-bucket", "abc1234567890", distribution_id="E123"
            )
        self.assertEqual(summary["copied"], 2)
        self.assertEqual(summary["deleted"], 1)
        # Each snapshot file is copied to the same name at the root.
        copied = {
            call.kwargs["Key"] for call in s3.copy_object.call_args_list
        }
        self.assertEqual(copied, {"index.html", "styles.css"})
        for call in s3.copy_object.call_args_list:
            self.assertEqual(call.kwargs["Bucket"], "my-bucket")
            self.assertTrue(
                call.kwargs["CopySource"]["Key"].startswith("previews/abc1234/")
            )
        # The file that is live but not in the snapshot is deleted.
        deleted = {
            obj["Key"]
            for call in s3.delete_objects.call_args_list
            for obj in call.kwargs["Delete"]["Objects"]
        }
        self.assertEqual(deleted, {"old.html"})
        # The snapshots folder itself is never deleted.
        self.assertFalse(any(key.startswith("previews/") for key in deleted))

    def test_missing_snapshot_stops_and_changes_nothing(self):
        s3, cloudfront = self._clients(snapshot_keys=[])
        with self._patch_boto(s3, cloudfront):
            with self.assertRaises(ValueError) as raised:
                rollback.rollback("my-bucket", "abc1234", distribution_id="E123")
        self.assertIn("no snapshot", str(raised.exception))
        s3.copy_object.assert_not_called()
        s3.delete_objects.assert_not_called()
        cloudfront.create_invalidation.assert_not_called()

    def test_no_invalidation_without_distribution_id(self):
        s3, cloudfront = self._clients()
        with self._patch_boto(s3, cloudfront):
            summary = rollback.rollback("my-bucket", "abc1234")
        cloudfront.create_invalidation.assert_not_called()
        self.assertIsNone(summary["invalidation_id"])

    def test_invalidation_covers_every_path(self):
        s3, cloudfront = self._clients()
        with self._patch_boto(s3, cloudfront):
            summary = rollback.rollback(
                "my-bucket", "abc1234", distribution_id="E123"
            )
        cloudfront.create_invalidation.assert_called_once()
        _, kwargs = cloudfront.create_invalidation.call_args
        self.assertEqual(kwargs["DistributionId"], "E123")
        self.assertEqual(
            kwargs["InvalidationBatch"]["Paths"]["Items"], ["/*"]
        )
        self.assertEqual(summary["invalidation_id"], "INV1")


if __name__ == "__main__":
    unittest.main()
