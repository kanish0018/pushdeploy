"""Tests for the webhook receiver.

urllib and the deploy engine are mocked, so no test touches the network
or real AWS. The tests check the receiver's decisions: a genuine push to
main deploys, anything unsigned or off-main is ignored, and a bad
signature deploys nothing.
"""

import hashlib
import hmac
import io
import json
import os
import tarfile
import unittest
from pathlib import Path
from unittest import mock

# handler.py lives one folder up from this file, deploy.py in ../deploy-engine.
sys_path = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(sys_path))
sys.path.insert(0, str(sys_path.parent / "deploy-engine"))

import handler  # noqa: E402

SECRET = "test-secret"
ENV = {
    "GITHUB_WEBHOOK_SECRET": SECRET,
    "DEPLOY_BUCKET": "my-bucket",
    "DISTRIBUTION_ID": "E123",
}


def _make_tarball():
    """A tiny fake GitHub tarball: one folder, two files inside it."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, content in [
            ("index.html", b"<h1>hi</h1>"),
            ("styles.css", b"body {}"),
        ]:
            info = tarfile.TarInfo(f"owner-repo-abc123/{name}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def _push_payload(ref="refs/heads/main"):
    return {
        "ref": ref,
        "after": "abc123",
        "repository": {"full_name": "owner/repo"},
    }


def _event(payload, event_type="push", signature="valid", secret=SECRET):
    """Build an API Gateway version-2 event.

    signature="valid" signs the body with the secret, "bad" signs it
    with the wrong secret, None leaves the header out entirely.
    """
    body = json.dumps(payload)
    if signature == "valid":
        signature = "sha256=" + hmac.new(
            secret.encode(), body.encode(), hashlib.sha256
        ).hexdigest()
    elif signature == "bad":
        signature = "sha256=" + hmac.new(
            b"wrong-secret", body.encode(), hashlib.sha256
        ).hexdigest()
    headers = {"X-GitHub-Event": event_type}
    if signature is not None:
        headers["X-Hub-Signature-256"] = signature
    return {
        "body": body,
        "isBase64Encoded": False,
        "headers": headers,
    }


def _deploy_result():
    return {
        "bucket": "my-bucket",
        "uploaded": 2,
        "invalidation_id": "INV1",
        "dry_run": False,
    }


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.tarball = _make_tarball()

    def _run(self, event, env=None):
        """Call the handler with urlopen and deploy mocked."""
        with mock.patch.dict(os.environ, env if env is not None else ENV):
            with mock.patch.object(
                handler.urllib.request,
                "urlopen",
                return_value=io.BytesIO(self.tarball),
            ) as mock_urlopen:
                with mock.patch.object(
                    handler.deploy, "deploy", return_value=_deploy_result()
                ) as mock_deploy:
                    response = handler.lambda_handler(event, None)
        return response, mock_urlopen, mock_deploy

    def test_valid_signature_push_to_main_deploys(self):
        response, mock_urlopen, mock_deploy = self._run(
            _event(_push_payload())
        )
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["status"], "deployed")
        self.assertEqual(body["repository"], "owner/repo")
        self.assertEqual(body["sha"], "abc123")
        self.assertEqual(body["uploaded"], 2)
        self.assertEqual(body["invalidation_id"], "INV1")
        # The code was really downloaded from the commit tarball URL.
        url = mock_urlopen.call_args[0][0].full_url
        self.assertEqual(
            url, "https://codeload.github.com/owner/repo/tarball/abc123"
        )
        mock_deploy.assert_called_once()

    def test_bad_signature_returns_401_and_does_not_deploy(self):
        response, _, mock_deploy = self._run(
            _event(_push_payload(), signature="bad")
        )
        self.assertEqual(response["statusCode"], 401)
        mock_deploy.assert_not_called()

    def test_missing_signature_returns_401(self):
        response, _, mock_deploy = self._run(
            _event(_push_payload(), signature=None)
        )
        self.assertEqual(response["statusCode"], 401)
        mock_deploy.assert_not_called()

    def test_ping_event_is_ignored(self):
        response, mock_urlopen, mock_deploy = self._run(
            _event({"zen": "hello"}, event_type="ping")
        )
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["status"], "ignored")
        mock_urlopen.assert_not_called()
        mock_deploy.assert_not_called()

    def test_push_to_other_branch_is_ignored(self):
        response, mock_urlopen, mock_deploy = self._run(
            _event(_push_payload(ref="refs/heads/dev"))
        )
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["status"], "ignored")
        mock_urlopen.assert_not_called()
        mock_deploy.assert_not_called()

    def test_deploy_called_with_extracted_folder_and_env_values(self):
        _, _, mock_deploy = self._run(_event(_push_payload()))
        folder, bucket, distribution_id = mock_deploy.call_args[0]
        # The folder handed to the deploy engine is the real unpacked
        # code, not a path that was never downloaded.
        self.assertEqual(
            (Path(folder) / "index.html").read_text(), "<h1>hi</h1>"
        )
        self.assertEqual(
            (Path(folder) / "styles.css").read_text(), "body {}"
        )
        self.assertEqual(bucket, "my-bucket")
        self.assertEqual(distribution_id, "E123")

    def test_missing_secret_returns_500(self):
        env = {
            "DEPLOY_BUCKET": "my-bucket",
            "DISTRIBUTION_ID": "E123",
        }
        response, _, mock_deploy = self._run(_event(_push_payload()), env=env)
        self.assertEqual(response["statusCode"], 500)
        mock_deploy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
