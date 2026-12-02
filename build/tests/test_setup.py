"""Tests for the build step setup script.

boto3 is mocked throughout, so no test touches real AWS. The tests check
the script's decisions: what it creates, what it attaches, and that a
dry run makes zero AWS calls.
"""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# setup.py lives one folder up from this file.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import setup  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402


def _error(code):
    """The error boto3 raises for a named failure."""
    return ClientError({"Error": {"Code": code, "Message": code}}, "Test")


ARGS = [
    "--repo", "owner/repo",
    "--bucket", "my-bucket",
    "--distribution-id", "E123",
    "--site-dir", "demo-site",
]


class SetupTests(unittest.TestCase):
    def _clients(self):
        iam = mock.MagicMock()
        iam.create_role.return_value = {
            "Role": {"Arn": "arn:aws:iam::123:role/pushdeploy-build-role"}
        }
        codebuild = mock.MagicMock()
        codebuild.create_project.return_value = {
            "project": {"arn": "arn:aws:codebuild:ap-south-1:123:project/pushdeploy-build"}
        }
        return iam, codebuild

    def _patch_boto(self, iam, codebuild):
        """Make boto3.client return our mocks instead of real AWS clients."""

        def fake_client(service, **kwargs):
            return {"iam": iam, "codebuild": codebuild}[service]

        return mock.patch.object(setup.boto3, "client", side_effect=fake_client)

    def test_dry_run_makes_zero_aws_calls(self):
        with mock.patch.object(setup.boto3, "client") as mock_client:
            output = io.StringIO()
            with redirect_stdout(output):
                result = setup.main(ARGS + ["--dry-run"])
            mock_client.assert_not_called()
        self.assertEqual(result, 0)
        # The plan is still printed, so a human can check it.
        text = output.getvalue()
        self.assertIn("pushdeploy-build-role", text)
        self.assertIn("https://github.com/owner/repo.git", text)
        self.assertIn("aws/codebuild/standard:7.0", text)
        self.assertIn("BUCKET=my-bucket", text)
        self.assertIn("SITE_DIR=demo-site", text)
        self.assertIn("DISTRIBUTION_ID=E123", text)
        self.assertIn("codebuild:StartBuild", text)
        self.assertIn("Nothing was sent to AWS.", text)

    def test_creates_role_with_codebuild_trust_and_policies(self):
        iam, codebuild = self._clients()
        with self._patch_boto(iam, codebuild):
            setup.main(ARGS)
        iam.create_role.assert_called_once()
        _, kwargs = iam.create_role.call_args
        self.assertEqual(kwargs["RoleName"], "pushdeploy-build-role")
        # Only the CodeBuild service may wear this role.
        self.assertIn(
            "codebuild.amazonaws.com",
            kwargs["AssumeRolePolicyDocument"],
        )
        attached = {
            call.kwargs["PolicyArn"]
            for call in iam.attach_role_policy.call_args_list
        }
        self.assertEqual(
            attached,
            {
                "arn:aws:iam::aws:policy/AmazonS3FullAccess",
                "arn:aws:iam::aws:policy/CloudFrontFullAccess",
                "arn:aws:iam::aws:policy/CloudWatchLogsFullAccess",
            },
        )

    def test_creates_project_with_right_source_image_and_env(self):
        iam, codebuild = self._clients()
        with self._patch_boto(iam, codebuild):
            setup.main(ARGS)
        codebuild.create_project.assert_called_once()
        _, kwargs = codebuild.create_project.call_args
        self.assertEqual(kwargs["name"], "pushdeploy-build")
        self.assertEqual(kwargs["source"]["type"], "GITHUB")
        self.assertEqual(
            kwargs["source"]["location"], "https://github.com/owner/repo.git"
        )
        self.assertEqual(kwargs["source"]["buildspec"], "build/buildspec.yml")
        self.assertEqual(kwargs["artifacts"], {"type": "NO_ARTIFACTS"})
        self.assertEqual(
            kwargs["environment"]["image"], "aws/codebuild/standard:7.0"
        )
        env = {
            item["name"]: item["value"]
            for item in kwargs["environment"]["environmentVariables"]
        }
        self.assertEqual(
            env,
            {
                "BUCKET": "my-bucket",
                "SITE_DIR": "demo-site",
                "DISTRIBUTION_ID": "E123",
            },
        )
        self.assertEqual(
            kwargs["serviceRole"], "arn:aws:iam::123:role/pushdeploy-build-role"
        )

    def test_webhook_role_gets_start_build_on_this_project_only(self):
        iam, codebuild = self._clients()
        with self._patch_boto(iam, codebuild):
            setup.main(ARGS)
        iam.put_role_policy.assert_called_once()
        _, kwargs = iam.put_role_policy.call_args
        self.assertEqual(kwargs["RoleName"], "pushdeploy-webhook-role")
        self.assertEqual(kwargs["PolicyName"], "pushdeploy-start-build")
        import json

        policy = json.loads(kwargs["PolicyDocument"])
        statement = policy["Statement"][0]
        self.assertEqual(statement["Action"], "codebuild:StartBuild")
        self.assertEqual(
            statement["Resource"],
            "arn:aws:codebuild:ap-south-1:123:project/pushdeploy-build",
        )

    def test_rerun_updates_project_instead_of_crashing(self):
        iam, codebuild = self._clients()
        codebuild.create_project.side_effect = _error(
            "ResourceAlreadyExistsException"
        )
        codebuild.update_project.return_value = {
            "project": {"arn": "arn:aws:codebuild:ap-south-1:123:project/pushdeploy-build"}
        }
        with self._patch_boto(iam, codebuild):
            result = setup.main(ARGS)
        self.assertEqual(result, 0)
        codebuild.update_project.assert_called_once()

    def test_rerun_reuses_role_instead_of_crashing(self):
        iam, codebuild = self._clients()
        iam.create_role.side_effect = _error("EntityAlreadyExists")
        iam.get_role.return_value = {
            "Role": {"Arn": "arn:aws:iam::123:role/pushdeploy-build-role"}
        }
        with self._patch_boto(iam, codebuild):
            result = setup.main(ARGS)
        self.assertEqual(result, 0)
        iam.get_role.assert_called_once_with(
            RoleName="pushdeploy-build-role"
        )

    def test_missing_webhook_role_warns_instead_of_crashing(self):
        iam, codebuild = self._clients()
        iam.put_role_policy.side_effect = _error("NoSuchEntity")
        output = io.StringIO()
        with self._patch_boto(iam, codebuild):
            with redirect_stdout(output):
                result = setup.main(ARGS)
        self.assertEqual(result, 0)
        self.assertIn("not found yet", output.getvalue())

    def test_distribution_id_is_optional(self):
        iam, codebuild = self._clients()
        args = [
            "--repo", "owner/repo",
            "--bucket", "my-bucket",
        ]
        with self._patch_boto(iam, codebuild):
            setup.main(args)
        _, kwargs = codebuild.create_project.call_args
        env = {
            item["name"]: item["value"]
            for item in kwargs["environment"]["environmentVariables"]
        }
        self.assertEqual(env, {"BUCKET": "my-bucket", "SITE_DIR": "."})
        self.assertNotIn("DISTRIBUTION_ID", env)


if __name__ == "__main__":
    unittest.main()
