"""Tests for the webhook receiver.

boto3 is mocked, so no test touches real AWS. The tests check the
receiver's decisions: a genuine push to main starts a build, anything
unsigned or off-main is ignored, and a bad signature starts nothing.
"""

import hashlib
import hmac
import json
import os
import unittest
from pathlib import Path
from unittest import mock

# handler.py lives one folder up from this file.
sys_path = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(sys_path))

import handler  # noqa: E402

SECRET = "test-secret"
ENV = {
    "GITHUB_WEBHOOK_SECRET": SECRET,
    "CODEBUILD_PROJECT": "pushdeploy-build",
}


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


class HandlerTests(unittest.TestCase):
    def _run(self, event, env=None):
        """Call the handler with the CodeBuild client mocked."""
        mock_codebuild = mock.MagicMock()
        mock_codebuild.start_build.return_value = {
            "build": {"id": "pushdeploy-build:abc-123"}
        }
        with mock.patch.dict(os.environ, env if env is not None else ENV):
            with mock.patch.object(
                handler.boto3, "client", return_value=mock_codebuild
            ):
                response = handler.lambda_handler(event, None)
        return response, mock_codebuild

    def test_valid_signature_push_to_main_starts_build(self):
        response, mock_codebuild = self._run(_event(_push_payload()))
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["status"], "build_started")
        self.assertEqual(body["repository"], "owner/repo")
        self.assertEqual(body["sha"], "abc123")
        self.assertEqual(body["build_id"], "pushdeploy-build:abc-123")
        # The build is started for this exact commit, on the project
        # the function was configured with.
        mock_codebuild.start_build.assert_called_once_with(
            projectName="pushdeploy-build", sourceVersion="abc123"
        )

    def test_bad_signature_returns_401_and_starts_nothing(self):
        response, mock_codebuild = self._run(
            _event(_push_payload(), signature="bad")
        )
        self.assertEqual(response["statusCode"], 401)
        mock_codebuild.start_build.assert_not_called()

    def test_missing_signature_returns_401(self):
        response, mock_codebuild = self._run(
            _event(_push_payload(), signature=None)
        )
        self.assertEqual(response["statusCode"], 401)
        mock_codebuild.start_build.assert_not_called()

    def test_ping_event_is_ignored(self):
        response, mock_codebuild = self._run(
            _event({"zen": "hello"}, event_type="ping")
        )
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["status"], "ignored")
        mock_codebuild.start_build.assert_not_called()

    def test_push_to_other_branch_is_ignored(self):
        response, mock_codebuild = self._run(
            _event(_push_payload(ref="refs/heads/dev"))
        )
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["status"], "ignored")
        mock_codebuild.start_build.assert_not_called()

    def test_missing_secret_returns_500(self):
        env = {"CODEBUILD_PROJECT": "pushdeploy-build"}
        response, mock_codebuild = self._run(_event(_push_payload()), env=env)
        self.assertEqual(response["statusCode"], 500)
        mock_codebuild.start_build.assert_not_called()

    def test_missing_project_returns_500(self):
        env = {"GITHUB_WEBHOOK_SECRET": SECRET}
        response, mock_codebuild = self._run(_event(_push_payload()), env=env)
        self.assertEqual(response["statusCode"], 500)
        body = json.loads(response["body"])
        self.assertIn("CODEBUILD_PROJECT", body["error"])
        mock_codebuild.start_build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
