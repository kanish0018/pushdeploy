#!/usr/bin/env python3
"""Create the PushDeploy webhook in AWS.

One script builds the five pieces a GitHub push needs to start a deploy
by itself:

  1. An IAM role the Lambda function wears while it runs (the permission
     to upload to S3, invalidate CloudFront, and write its own logs).
  2. A deployment zip: handler.py plus the deploy engine, side by side.
  3. The Lambda function itself, with its settings in environment
     variables (never written in the code).
  4. An HTTP API (API Gateway) with a POST /webhook route that wakes
     the Lambda function up, and the permission for API Gateway to call it.
  5. The webhook URL, printed at the end — paste it into the GitHub
     repository settings.

Usage (from the repo root):

    python webhook/setup.py --bucket pushdeploy-demo-kanish \
        --distribution-id E1234567890ABC \
        --webhook-secret 'a-long-random-string'

See what it would do without touching AWS:

    python webhook/setup.py --bucket pushdeploy-demo-kanish \
        --distribution-id E1234567890ABC \
        --webhook-secret 'a-long-random-string' --dry-run

The webhook secret is the shared password between GitHub and this
function. It is read from the --webhook-secret flag and is never
printed. Generate one with, for example:
    python -c "import secrets; print(secrets.token_hex(32))"
"""

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

# The AWS region everything lives in. ap-south-1 is Mumbai, closest to India.
DEFAULT_REGION = "ap-south-1"
DEFAULT_FUNCTION_NAME = "pushdeploy-webhook"
DEFAULT_API_NAME = "pushdeploy-webhook"

# The trust policy: who is allowed to wear this role. Only the Lambda
# service may assume it, and only so it can run a function.
TRUST_POLICY = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {"Service": "lambda.amazonaws.com"},
            "Action": "sts:AssumeRole",
        }
    ],
}

# The starting permissions. Wide on purpose while learning, and only for
# this one function on your own account. They narrow later, to one scoped
# policy per piece (least privilege: each piece gets only the access it
# needs). AWSLambdaBasicExecutionRole only lets the function write its own
# logs to CloudWatch — it grants no access to your data.
POLICIES = [
    "arn:aws:iam::aws:policy/AmazonS3FullAccess",
    "arn:aws:iam::aws:policy/CloudFrontFullAccess",
    "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
]


def build_zip():
    """Pack handler.py and the deploy engine into one zip, in memory.

    The zip is what Lambda runs. Both files sit at the top level of it,
    so `import deploy` works inside handler.py.
    """
    here = Path(__file__).resolve().parent
    handler_path = here / "handler.py"
    deploy_path = here.parent / "deploy-engine" / "deploy.py"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(handler_path, "handler.py")
        archive.write(deploy_path, "deploy.py")
    return buffer.getvalue()


def print_plan(args):
    """Print the whole plan. Called by --dry-run; makes zero AWS calls."""
    print("[dry run] Would create IAM role: pushdeploy-webhook-role")
    print("[dry run]   Trust policy: only lambda.amazonaws.com may assume it.")
    print("[dry run]   Attach policies:")
    for policy in POLICIES:
        print(f"[dry run]     {policy}")
    print("[dry run] Would build a deployment zip from:")
    print("[dry run]   webhook/handler.py")
    print("[dry run]   deploy-engine/deploy.py")
    print(f"[dry run] Would create Lambda function: {args.function_name}")
    print("[dry run]   Runtime: python3.12, handler: handler.lambda_handler")
    print("[dry run]   Timeout: 120s, memory: 512 MB")
    print("[dry run]   Environment variables (names only, values never printed):")
    print("[dry run]     GITHUB_WEBHOOK_SECRET=<from --webhook-secret>")
    print(f"[dry run]     DEPLOY_BUCKET={args.bucket}")
    if args.distribution_id:
        print(f"[dry run]     DISTRIBUTION_ID={args.distribution_id}")
    print(f"[dry run] Would create HTTP API: {args.api_name}")
    print("[dry run]   Route: POST /webhook -> the Lambda function")
    print("[dry run]   Stage: $default (auto-deploy)")
    print("[dry run] Would allow API Gateway to call the function.")
    print("[dry run] Webhook URL would be:")
    print(f"[dry run]   https://<api-id>.execute-api.{args.region}.amazonaws.com/webhook")
    print("[dry run] Nothing was sent to AWS.")


def create_role(iam, role_name):
    """Create the execution role (or reuse it if it already exists)."""
    try:
        role = iam.create_role(
            RoleName=role_name,
            AssumeRolePolicyDocument=json.dumps(TRUST_POLICY),
            Description="PushDeploy webhook: lets the function deploy to S3 and CloudFront.",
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


def create_or_update_function(lambda_client, args, role_arn, zip_bytes):
    """Create the Lambda function, or update it if it already exists.

    Updating on a second run is what makes the script safe to re-run:
    change handler.py, run setup.py again, and the live function gets
    the new code.
    """
    environment = {
        "Variables": {
            "GITHUB_WEBHOOK_SECRET": args.webhook_secret,
            "DEPLOY_BUCKET": args.bucket,
        }
    }
    if args.distribution_id:
        environment["Variables"]["DISTRIBUTION_ID"] = args.distribution_id
    try:
        function = lambda_client.create_function(
            FunctionName=args.function_name,
            Runtime="python3.12",
            Role=role_arn,
            Handler="handler.lambda_handler",
            Code={"ZipFile": zip_bytes},
            Environment=environment,
            Timeout=120,
            MemorySize=512,
            Description="PushDeploy webhook: a GitHub push starts a deploy by itself.",
        )
        print(f"Created Lambda function: {args.function_name}")
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceConflictException":
            raise
        lambda_client.update_function_code(
            FunctionName=args.function_name, ZipFile=zip_bytes
        )
        lambda_client.update_function_configuration(
            FunctionName=args.function_name,
            Role=role_arn,
            Handler="handler.lambda_handler",
            Runtime="python3.12",
            Environment=environment,
            Timeout=120,
            MemorySize=512,
        )
        function = lambda_client.get_function(FunctionName=args.function_name)
        print(f"Lambda function already exists, updated it: {args.function_name}")
    return function["FunctionArn"]


def create_api(api_client, lambda_client, args, function_arn, account_id):
    """Create the HTTP API and the POST /webhook route to the function."""
    api = api_client.create_api(
        Name=args.api_name,
        ProtocolType="HTTP",
        Description="PushDeploy webhook: GitHub pushes arrive here.",
    )
    api_id = api["ApiId"]
    integration = api_client.create_integration(
        ApiId=api_id,
        IntegrationType="AWS_PROXY",
        IntegrationUri=function_arn,
        PayloadFormatVersion="2.0",
        IntegrationMethod="POST",
    )
    api_client.create_route(
        ApiId=api_id,
        RouteKey="POST /webhook",
        Target=f"integrations/{integration['IntegrationId']}",
    )
    api_client.create_stage(
        ApiId=api_id, StageName="$default", AutoDeploy=True
    )
    print(f"Created HTTP API: {args.api_name} (id {api_id})")
    print("Created route: POST /webhook")
    # API Gateway needs explicit permission to wake the function up.
    # The SourceArn limits it to calls coming through this one API.
    try:
        lambda_client.add_permission(
            FunctionName=args.function_name,
            StatementId="apigateway-invoke",
            Action="lambda:InvokeFunction",
            Principal="apigateway.amazonaws.com",
            SourceArn=(
                f"arn:aws:execute-api:{args.region}:{account_id}:{api_id}/*/*"
            ),
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceConflictException":
            raise
        print("API Gateway permission already exists, keeping it.")
    return api_id


def main(argv=None):
    """Read the command line and build the webhook."""
    parser = argparse.ArgumentParser(
        description="Create the PushDeploy webhook in AWS "
        "(Lambda + API Gateway + IAM role)."
    )
    parser.add_argument(
        "--bucket",
        required=True,
        help="S3 bucket the site deploys to, e.g. pushdeploy-demo-kanish",
    )
    parser.add_argument(
        "--distribution-id",
        default=None,
        help="CloudFront distribution id, e.g. E1234567890ABC. "
        "Optional — without it the files are uploaded but the old cached "
        "copies stay until they expire.",
    )
    parser.add_argument(
        "--webhook-secret",
        required=True,
        help="the shared secret GitHub signs requests with. "
        "Never printed. Generate one with: "
        "python -c \"import secrets; print(secrets.token_hex(32))\"",
    )
    parser.add_argument(
        "--region",
        default=DEFAULT_REGION,
        help=f"AWS region (default {DEFAULT_REGION})",
    )
    parser.add_argument(
        "--function-name",
        default=DEFAULT_FUNCTION_NAME,
        help=f"Lambda function name (default {DEFAULT_FUNCTION_NAME})",
    )
    parser.add_argument(
        "--api-name",
        default=DEFAULT_API_NAME,
        help=f"HTTP API name (default {DEFAULT_API_NAME})",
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
    lambda_client = boto3.client("lambda", region_name=args.region)
    api_client = boto3.client("apigatewayv2", region_name=args.region)
    sts = boto3.client("sts", region_name=args.region)

    role_arn = create_role(iam, "pushdeploy-webhook-role")
    zip_bytes = build_zip()
    print(f"Built deployment zip ({len(zip_bytes)} bytes).")
    function_arn = create_or_update_function(
        lambda_client, args, role_arn, zip_bytes
    )
    account_id = sts.get_caller_identity()["Account"]
    api_id = create_api(
        api_client, lambda_client, args, function_arn, account_id
    )

    url = f"https://{api_id}.execute-api.{args.region}.amazonaws.com/webhook"
    print()
    print("Webhook ready")
    print(f"  URL: {url}")
    print("  Paste it into the GitHub repository settings:")
    print("  Settings -> Webhooks -> Add webhook")
    print("  Payload URL: the URL above")
    print("  Content type: application/json")
    print("  Secret: the same value you passed as --webhook-secret")
    print("  Events: just the push event")
    return 0


if __name__ == "__main__":
    sys.exit(main())
