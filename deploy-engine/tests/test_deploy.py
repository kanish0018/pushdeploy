"""Tests for the deploy engine.

boto3 is mocked throughout, so no test touches real AWS. The tests check
the engine's decisions: when it creates a bucket, what it uploads, what
it invalidates, and that a dry run makes zero AWS calls.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# deploy.py lives one folder up from this file.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import deploy  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402


def _not_found_error():
    """The error boto3 raises when a bucket does not exist."""
    return ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadBucket")


class DeployTests(unittest.TestCase):
    def setUp(self):
        # A small fake website: two files at the top, one in a subfolder.
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        (self.folder / "index.html").write_text("<h1>hi</h1>")
        (self.folder / "styles.css").write_text("body {}")
        (self.folder / "images").mkdir()
        (self.folder / "images" / "logo.png").write_bytes(b"\x89PNG")

    def tearDown(self):
        self.tmp.cleanup()

    def _clients(self, missing_bucket=False):
        s3 = mock.MagicMock()
        if missing_bucket:
            s3.head_bucket.side_effect = _not_found_error()
        cloudfront = mock.MagicMock()
        cloudfront.create_invalidation.return_value = {
            "Invalidation": {"Id": "INV123"}
        }
        return s3, cloudfront

    def _patch_boto(self, s3, cloudfront):
        """Make boto3.client return our mocks instead of real AWS clients."""

        def fake_client(service, **kwargs):
            return {"s3": s3, "cloudfront": cloudfront}[service]

        return mock.patch.object(deploy.boto3, "client", side_effect=fake_client)

    def test_creates_bucket_when_missing(self):
        s3, cloudfront = self._clients(missing_bucket=True)
        with self._patch_boto(s3, cloudfront):
            deploy.deploy(str(self.folder), "my-bucket")
        s3.create_bucket.assert_called_once()
        _, kwargs = s3.create_bucket.call_args
        self.assertEqual(kwargs["Bucket"], "my-bucket")
        self.assertEqual(
            kwargs["CreateBucketConfiguration"]["LocationConstraint"], "ap-south-1"
        )
        # A new bucket must be locked down: public access blocked.
        s3.put_public_access_block.assert_called_once()
        _, kwargs = s3.put_public_access_block.call_args
        self.assertTrue(
            all(kwargs["PublicAccessBlockConfiguration"].values())
        )

    def test_does_not_create_bucket_when_it_exists(self):
        s3, cloudfront = self._clients(missing_bucket=False)
        with self._patch_boto(s3, cloudfront):
            deploy.deploy(str(self.folder), "my-bucket")
        s3.create_bucket.assert_not_called()
        s3.put_public_access_block.assert_not_called()

    def test_uploads_every_file_with_relative_keys(self):
        s3, cloudfront = self._clients()
        with self._patch_boto(s3, cloudfront):
            summary = deploy.deploy(str(self.folder), "my-bucket")
        self.assertEqual(summary["uploaded"], 3)
        self.assertEqual(s3.upload_file.call_count, 3)
        keys = {
            call.args[2] for call in s3.upload_file.call_args_list
        }
        self.assertEqual(
            keys, {"index.html", "styles.css", "images/logo.png"}
        )

    def test_invalidation_called_with_star(self):
        s3, cloudfront = self._clients()
        with self._patch_boto(s3, cloudfront):
            summary = deploy.deploy(
                str(self.folder), "my-bucket", distribution_id="E123"
            )
        cloudfront.create_invalidation.assert_called_once()
        _, kwargs = cloudfront.create_invalidation.call_args
        self.assertEqual(kwargs["DistributionId"], "E123")
        self.assertEqual(
            kwargs["InvalidationBatch"]["Paths"]["Items"], ["/*"]
        )
        self.assertEqual(summary["invalidation_id"], "INV123")

    def test_no_invalidation_without_distribution_id(self):
        s3, cloudfront = self._clients()
        with self._patch_boto(s3, cloudfront):
            summary = deploy.deploy(str(self.folder), "my-bucket")
        cloudfront.create_invalidation.assert_not_called()
        self.assertIsNone(summary["invalidation_id"])

    def test_dry_run_makes_zero_aws_calls(self):
        with mock.patch.object(deploy.boto3, "client") as mock_client:
            output = io.StringIO()
            with redirect_stdout(output):
                summary = deploy.deploy(
                    str(self.folder),
                    "my-bucket",
                    distribution_id="E123",
                    dry_run=True,
                )
            mock_client.assert_not_called()
        # The plan is still printed, so a human can check it.
        self.assertEqual(summary["uploaded"], 3)
        self.assertTrue(summary["dry_run"])
        text = output.getvalue()
        self.assertIn("index.html", text)
        self.assertIn("images/logo.png", text)
        self.assertIn("/*", text)

    def test_missing_folder_raises(self):
        with self.assertRaises(ValueError):
            deploy.deploy(str(self.folder / "no-such-folder"), "my-bucket")


if __name__ == "__main__":
    unittest.main()
