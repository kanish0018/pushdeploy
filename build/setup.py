#!/usr/bin/env python3
"""Create the PushDeploy build step in AWS.

One script builds the three pieces a push needs to be built before it
goes live:

  1. A CodeBuild service role: the permission the build wears while it
     runs (upload to S3, invalidate CloudFront, write its own logs).
  2. A CodeBuild project: which repository to build, which image to
     build it in, and the settings the buildspec reads (bucket,
     distribution id, site folder).
  3. A small permission on the webhook's Lambda role, so the webhook
     function is allowed to start a build on this project.

Usage (from the repo root):

    python build/setup.py --repo kanish0018/pushdeploy \\
        --bucket pushdeploy-demo-kanish \\
        --distribution-id E1234567890ABC \\
        --site-dir demo-site

See what it would do without touching AWS:

    python build/setup.py --repo kanish0018/pushdeploy \\
        --bucket pushdeploy-demo-kanish \\
        --distribution-id E1234567890ABC \\
        --site-dir demo-site --dry-run

One thing this script cannot do for you: CodeBuild needs permission to
read your GitHub repositories, and that connection is made once in the
AWS console (see build/README.md). Until it is done, builds fail with
an error about source credentials — that is the fix.
"""

import argparse
import json
import sys

import boto3
from botocore.exceptions import ClientError

# The AWS region everything lives in. ap-south-1 is Mumbai, closest to India.
DEFAULT_REGION = "ap-south-1"
DEFAULT_PROJECT_NAME = "pushdeploy-build"

# The build image: a standard Linux container with node, npm and the AWS
# CLI already installed. A new build starts from a clean copy of it
# every time, so one build can never pollute the next.
DEFAULT_IMAGE = "aws/codebuild/standard:7.0"

# The role the webhook's Lambda function wears. It already exists (the
# webhook setup created it); this script only adds one small permission
# to it, so the function may start builds on the new project.
WEBHOOK_ROLE_NAME = "pushdeploy-webhook-role"
WEBHOOK_POLICY_NAME = "pushdeploy-start-build"

# The trust policy: who is allowed to wear this role. Only the CodeBuild
# service may assume it, and only so it can run a build.
TRUST_POLICY = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {"Service": "codebuild.amazonaws.com"},
            "Action": "sts:AssumeRole",
        }
    ],
}

# The starting permissions. Wide on purpose while learning, and only for
# this one build on your own account. They narrow later, to one scoped
# policy per piece (least privilege: each piece gets only the access it
# needs). CloudWatchLogsFullAccess only lets the build write its own
# logs — it grants no access to your data.
POLICIES = [
    "arn:aws:iam::aws:policy/AmazonS3FullAccess",
    "arn:aws:iam::aws:policy/CloudFrontFullAccess",
    "arn:aws:iam::aws:policy/CloudWatchLogsFullAccess",
]


def print_plan(args):
    """Print the whole plan. Called by --dry-run; makes zero AWS calls."""
    print("[dry run] Would create IAM role: pushdeploy-build-role")
    print("[dry run]   Trust policy: only codebuild.amazonaws.com may assume it.")
    print("[dry run]   Attach policies:")
    for policy in POLICIES:
        print(f"[dry run]     {policy}")
    print(f"[dry run] Would create CodeBuild project: {args.project_name}")
    print(f"[dry run]   Source: GitHub https://github.com/{args.repo}.git")
    print(f"[dry run]   Buildspec: {args.buildspec}")
    print(f"[dry run]   Image: {DEFAULT_IMAGE}")
    print("[dry run]   Environment variables (names and values, none are secret):")
    print(f"[dry run]     BUCKET={args.bucket}")
    print(f"[dry run]     SITE_DIR={args.site_dir}")
    if args.distribution_id:
        print(f"[dry run]     DISTRIBUTION_ID={args.distribution_id}")
    print("[dry run] Would allow the webhook role to start builds on it:")
    print(f"[dry run]   Role: {WEBHOOK_ROLE_NAME}")
    print(f"[dry run]   Policy: {WEBHOOK_POLICY_NAME} (codebuild:StartBuild, this project only)")
    print("[dry run] Remember: connect GitHub once in the CodeBuild console")
    print("[dry run] (see build/README.md) before the first build, or it")
    print("[dry run] will fail on source credentials.")
    print("[dry run] Nothing was sent to AWS.")


def create_role(iam, role_name):
    """Create the build service role (or reuse it if it already exists)."""
    try:
        role = iam.create_role(
            RoleName=role_name,
            AssumeRolePolicyDocument=json.dumps(TRUST_POLICY),
            Description="PushDeploy build: lets a build upload to S3 and CloudFront.",
        )
        print(f"Created IAM role: {role_name}")
    except ClientError as error:
        if error.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
        role = iam.get_role(RoleName=role_name)
        print(f"IAM role already exists, reusing it: {role_name}")
    for policy in POLICIES:
        iam.attach_role_policy(RoleName=role_name, PolicyArn=policy)
    print(f"Attached {len(POLICIES)} policies to the role.")
    return role["Role"]["Arn"]


def _environment(args):
    """The settings the buildspec reads, as CodeBuild wants them."""
    variables = [
        {"name": "BUCKET", "value": args.bucket, "type": "PLAINTEXT"},
        {"name": "SITE_DIR", "value": args.site_dir, "type": "PLAINTEXT"},
    ]
    if args.distribution_id:
        variables.append(
            {"name": "DISTRIBUTION_ID", "value": args.distribution_id, "type": "PLAINTEXT"}
        )
    return variables


def create_or_update_project(codebuild, args, role_arn):
    """Create the CodeBuild project, or update it if it already exists.

    Updating on a second run is what makes the script safe to re-run:
    change a setting, run setup.py again, and the live project gets
    the new settings.
    """
    settings = {
        "name": args.project_name,
        "description": "PushDeploy build: builds a pushed site and puts it live.",
        "source": {
            "type": "GITHUB",
            "location": f"https://github.com/{args.repo}.git",
            # The buildspec lives in this repo. When the site is a
            # different repository, copy build/buildspec.yml into that
            # repository and pass its path with --buildspec.
            "buildspec": args.buildspec,
        },
        # The build uploads the files itself in the buildspec, so
        # CodeBuild needs no artifact output of its own.
        "artifacts": {"type": "NO_ARTIFACTS"},
        "environment": {
            "type": "LINUX_CONTAINER",
            "image": DEFAULT_IMAGE,
            "computeType": "BUILD_GENERAL1_SMALL",
            "environmentVariables": _environment(args),
        },
        "serviceRole": role_arn,
    }
    try:
        project = codebuild.create_project(**settings)
        print(f"Created CodeBuild project: {args.project_name}")
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceAlreadyExistsException":
            raise
        project = codebuild.update_project(**settings)
        print(f"CodeBuild project already exists, updated it: {args.project_name}")
    return project["project"]["arn"]


def grant_webhook_start_build(iam, project_arn):
    """Let the webhook function start builds on this project.

    The webhook role already exists (the webhook setup created it), so
    this only adds one small inline policy to it: codebuild:StartBuild,
    on this one project, and nothing else. If the role is not there yet
    — the webhook setup has not been run — this warns instead of
    crashing, and the permission can be added by running this script
    again after the webhook setup.
    """
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "codebuild:StartBuild",
                "Resource": project_arn,
            }
        ],
    }
    try:
        iam.put_role_policy(
            RoleName=WEBHOOK_ROLE_NAME,
            PolicyName=WEBHOOK_POLICY_NAME,
            PolicyDocument=json.dumps(policy),
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "NoSuchEntity":
            raise
        print(
            f"Warning: webhook role {WEBHOOK_ROLE_NAME} not found yet. "
            "Run webhook/setup.py first, then run this script again to "
            "add the StartBuild permission."
        )
        return False
    print(
        f"Allowed the webhook role to start builds on {project_arn}."
    )
    return True


def main(argv=None):
    """Read the command line and build the build step."""
    parser = argparse.ArgumentParser(
        description="Create the PushDeploy build step in AWS "
        "(CodeBuild project + service role)."
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="GitHub repository to build, e.g. kanish0018/pushdeploy",
    )
    parser.add_argument(
        "--bucket",
        required=True,
        help="S3 bucket the finished site goes to, e.g. pushdeploy-demo-kanish",
    )
    parser.add_argument(
        "--distribution-id",
        default=None,
        help="CloudFront distribution id, e.g. E1234567890ABC. "
        "Optional — without it the files are uploaded but the old cached "
        "copies stay until they expire.",
    )
    parser.add_argument(
        "--site-dir",
        default=".",
        help="folder inside the repository that holds the website "
        "(default: the repository root). Use demo-site for the demo site "
        "in this repo.",
    )
    parser.add_argument(
        "--buildspec",
        default="build/buildspec.yml",
        help="path of the buildspec inside the repository "
        "(default build/buildspec.yml)",
    )
    parser.add_argument(
        "--project-name",
        default=DEFAULT_PROJECT_NAME,
        help=f"CodeBuild project name (default {DEFAULT_PROJECT_NAME})",
    )
    parser.add_argument(
        "--region",
        default=DEFAULT_REGION,
        help=f"AWS region (default {DEFAULT_REGION})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would happen without touching AWS at all",
    )
    args = parser.parse_args(argv)

    if args.dry_run:
        print_plan(args)
        return 0

    iam = boto3.client("iam", region_name=args.region)
    codebuild = boto3.client("codebuild", region_name=args.region)

    role_arn = create_role(iam, "pushdeploy-build-role")
    project_arn = create_or_update_project(codebuild, args, role_arn)
    grant_webhook_start_build(iam, project_arn)

    print()
    print("Build step ready")
    print(f"  Project: {args.project_name}")
    print(f"  Builds: https://github.com/{args.repo}")
    print("  Before the first build, connect GitHub once in the")
    print("  CodeBuild console (see build/README.md) — otherwise the")
    print("  build fails on source credentials.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
