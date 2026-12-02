#!/usr/bin/env python3
"""Create the PushDeploy dashboard in AWS.

One script builds the four pieces the dashboard needs:

  1. A DynamoDB table, pushdeploy-deployments: one record per build.
  2. Two Lambda functions: record (writes a record when a build
     changes state) and api (lists the latest records as JSON).
  3. An HTTP API (API Gateway) with a GET /deployments route that
     wakes the api function up, and the permission for API Gateway
     to call it.
  4. An EventBridge rule that matches CodeBuild build state changes
     for one project and calls the record function, plus the
     permission for EventBridge to call it.

Usage (from the repo root):

    python dashboard/setup.py --repo kanish0018/pushdeploy \
        --site-url https://d1234567890abc.cloudfront.net

See what it would do without touching AWS:

    python dashboard/setup.py --repo kanish0018/pushdeploy \
        --site-url https://d1234567890abc.cloudfront.net --dry-run

The site URL is the CloudFront address of the live site. If the
distribution does not exist yet, run this script after it is created,
with the real URL — or run it again later with the new URL, which
updates the record function.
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
DEFAULT_TABLE_NAME = "pushdeploy-deployments"
DEFAULT_FUNCTION_RECORD = "pushdeploy-record-deployment"
DEFAULT_FUNCTION_API = "pushdeploy-deployments-api"
DEFAULT_API_NAME = "pushdeploy-deployments"
DEFAULT_RULE_NAME = "pushdeploy-build-state"
DEFAULT_PROJECT_NAME = "pushdeploy-build"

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

# The starting permissions. Wide on purpose while learning, and only
# for these two functions on your own account. They narrow later, to
# one scoped policy per piece (least privilege: each piece gets only
# the access it needs). AWSLambdaBasicExecutionRole only lets a
# function write its own logs to CloudWatch — it grants no access to
# your data.
POLICIES = [
    "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
    "arn:aws:iam::aws:policy/AmazonDynamoDBFullAccess",
]


def build_zip(filename):
    """Pack one Lambda file into a zip, in memory."""
    here = Path(__file__).resolve().parent
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(here / filename, filename)
    return buffer.getvalue()


def print_plan(args):
    """Print the whole plan. Called by --dry-run; makes zero AWS calls."""
    print("[dry run] Would create DynamoDB table: pushdeploy-deployments")
    print("[dry run]   Partition key: build_id (String)")
    print("[dry run]   Billing: pay-per-request (nothing when idle)")
    print("[dry run] Would create IAM role: pushdeploy-dashboard-role")
    print("[dry run]   Trust policy: only lambda.amazonaws.com may assume it.")
    print("[dry run]   Attach policies:")
    for policy in POLICIES:
        print(f"[dry run]     {policy}")
    print("[dry run] Would create Lambda function: pushdeploy-record-deployment")
    print("[dry run]   Runtime: python3.12, handler: record.lambda_handler")
    print("[dry run]   Environment variables (names and values, none are secret):")
    print(f"[dry run]     TABLE_NAME={DEFAULT_TABLE_NAME}")
    print(f"[dry run]     REPOSITORY={args.repo}")
    print(f"[dry run]     SITE_URL={args.site_url}")
    print(f"[dry run]     BRANCH={args.branch}")
    print("[dry run] Would create Lambda function: pushdeploy-deployments-api")
    print("[dry run]   Runtime: python3.12, handler: api.lambda_handler")
    print("[dry run]   Environment variables:")
    print(f"[dry run]     TABLE_NAME={DEFAULT_TABLE_NAME}")
    print(f"[dry run] Would create HTTP API: {DEFAULT_API_NAME}")
    print("[dry run]   Route: GET /deployments -> the api function")
    print("[dry run]   Stage: $default (auto-deploy)")
    print("[dry run] Would allow API Gateway to call the api function.")
    print(f"[dry run] Would create EventBridge rule: {DEFAULT_RULE_NAME}")
    print("[dry run]   Matches: CodeBuild build state changes for project "
          f"{args.project_name}")
    print("[dry run]   Target: the record function")
    print("[dry run] Would allow EventBridge to call the record function.")
    print("[dry run] API URL would be:")
    print(f"[dry run]   https://<api-id>.execute-api.{args.region}.amazonaws.com/deployments")
    print("[dry run] Paste that URL into dashboard/index.html as API_URL.")
    print("[dry run] Nothing was sent to AWS.")


def create_table(dynamodb, table_name):
    """Create the deployments table (or reuse it if it already exists)."""
    try:
        dynamodb.create_table(
            TableName=table_name,
            KeySchema=[{"AttributeName": "build_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "build_id", "AttributeType": "S"}
            ],
            # Pay-per-request: no capacity to plan, and the table costs
            # nothing while no builds are being recorded.
            BillingMode="PAY_PER_REQUEST",
        )
        print(f"Created DynamoDB table: {table_name}")
        dynamodb.get_waiter("table_exists").wait(TableName=table_name)
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceInUseException":
            raise
        print(f"DynamoDB table already exists, reusing it: {table_name}")


def create_role(iam, role_name):
    """Create the execution role (or reuse it if it already exists)."""
    try:
        role = iam.create_role(
            RoleName=role_name,
            AssumeRolePolicyDocument=json.dumps(TRUST_POLICY),
            Description="PushDeploy dashboard: lets the functions use the deployments table.",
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


def create_or_update_function(lambda_client, name, zip_bytes, handler, env, role_arn):
    """Create a Lambda function, or update it if it already exists.

    Updating on a second run is what makes the script safe to re-run:
    change a setting, run setup.py again, and the live function gets
    the new code and settings.
    """
    environment = {"Variables": env}
    try:
        function = lambda_client.create_function(
            FunctionName=name,
            Runtime="python3.12",
            Role=role_arn,
            Handler=handler,
            Code={"ZipFile": zip_bytes},
            Environment=environment,
            Timeout=30,
            MemorySize=128,
            Description="PushDeploy dashboard.",
        )
        print(f"Created Lambda function: {name}")
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceConflictException":
            raise
        lambda_client.update_function_code(FunctionName=name, ZipFile=zip_bytes)
        lambda_client.update_function_configuration(
            FunctionName=name,
            Role=role_arn,
            Handler=handler,
            Runtime="python3.12",
            Environment=environment,
            Timeout=30,
            MemorySize=128,
        )
        function = lambda_client.get_function(FunctionName=name)
        print(f"Lambda function already exists, updated it: {name}")
    return function["FunctionArn"]


def create_api(api_client, lambda_client, args, function_arn, account_id):
    """Create the HTTP API and the GET /deployments route to the function.

    If an API with this name already exists (a second run of this
    script), it is reused instead of creating a duplicate.
    """
    api_id = None
    paginator = api_client.get_paginator("get_apis")
    for page in paginator.paginate():
        for api in page.get("Items", []):
            if api.get("Name") == args.api_name:
                api_id = api["ApiId"]
                break
        if api_id:
            break
    if api_id:
        print(f"HTTP API already exists, reusing it: {args.api_name} (id {api_id})")
    else:
        api = api_client.create_api(
            Name=args.api_name,
            ProtocolType="HTTP",
            Description="PushDeploy dashboard: lists deployments.",
        )
        api_id = api["ApiId"]
        print(f"Created HTTP API: {args.api_name} (id {api_id})")
    integration = api_client.create_integration(
        ApiId=api_id,
        IntegrationType="AWS_PROXY",
        IntegrationUri=function_arn,
        PayloadFormatVersion="2.0",
        IntegrationMethod="GET",
    )
    try:
        api_client.create_route(
            ApiId=api_id,
            RouteKey="GET /deployments",
            Target=f"integrations/{integration['IntegrationId']}",
        )
        print("Created route: GET /deployments")
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConflictException":
            raise
        print("Route GET /deployments already exists, keeping it.")
    try:
        api_client.create_stage(ApiId=api_id, StageName="$default", AutoDeploy=True)
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConflictException":
            raise
    # API Gateway needs explicit permission to wake the function up.
    # The SourceArn limits it to calls coming through this one API.
    try:
        lambda_client.add_permission(
            FunctionName=DEFAULT_FUNCTION_API,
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


def create_rule(events, lambda_client, args, function_arn, account_id):
    """Create the EventBridge rule that calls the record function.

    The rule matches only CodeBuild build state changes for one
    project, so other builds on the account never reach the function.
    """
    pattern = {
        "source": ["aws.codebuild"],
        "detail-type": ["CodeBuild Build State Change"],
        "detail": {"project-name": [args.project_name]},
    }
    rule = events.put_rule(
        Name=args.rule_name,
        EventPattern=json.dumps(pattern),
        Description="PushDeploy dashboard: record every build of this project.",
        State="ENABLED",
    )
    rule_arn = rule["RuleArn"]
    print(f"Created EventBridge rule: {args.rule_name}")
    events.put_targets(
        Rule=args.rule_name,
        Targets=[{"Id": "record-deployment", "Arn": function_arn}],
    )
    print("Added the record function as the rule's target.")
    # EventBridge needs explicit permission to wake the function up.
    # The SourceArn limits it to calls coming from this one rule.
    try:
        lambda_client.add_permission(
            FunctionName=DEFAULT_FUNCTION_RECORD,
            StatementId="eventbridge-invoke",
            Action="lambda:InvokeFunction",
            Principal="events.amazonaws.com",
            SourceArn=rule_arn,
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceConflictException":
            raise
        print("EventBridge permission already exists, keeping it.")
    return rule_arn


def main(argv=None):
    """Read the command line and build the dashboard."""
    parser = argparse.ArgumentParser(
        description="Create the PushDeploy dashboard in AWS "
        "(DynamoDB table + two Lambda functions + HTTP API + EventBridge rule)."
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="GitHub repository being built, e.g. kanish0018/pushdeploy",
    )
    parser.add_argument(
        "--site-url",
        required=True,
        help="live site address, e.g. https://d1234567890abc.cloudfront.net",
    )
    parser.add_argument(
        "--project-name",
        default=DEFAULT_PROJECT_NAME,
        help=f"CodeBuild project to watch (default {DEFAULT_PROJECT_NAME})",
    )
    parser.add_argument(
        "--branch",
        default="main",
        help="branch being built (default main)",
    )
    parser.add_argument(
        "--api-name",
        default=DEFAULT_API_NAME,
        help=f"HTTP API name (default {DEFAULT_API_NAME})",
    )
    parser.add_argument(
        "--rule-name",
        default=DEFAULT_RULE_NAME,
        help=f"EventBridge rule name (default {DEFAULT_RULE_NAME})",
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

    dynamodb = boto3.client("dynamodb", region_name=args.region)
    iam = boto3.client("iam", region_name=args.region)
    lambda_client = boto3.client("lambda", region_name=args.region)
    api_client = boto3.client("apigatewayv2", region_name=args.region)
    events = boto3.client("events", region_name=args.region)
    sts = boto3.client("sts", region_name=args.region)

    create_table(dynamodb, DEFAULT_TABLE_NAME)
    role_arn = create_role(iam, "pushdeploy-dashboard-role")
    record_arn = create_or_update_function(
        lambda_client,
        DEFAULT_FUNCTION_RECORD,
        build_zip("record.py"),
        "record.lambda_handler",
        {
            "TABLE_NAME": DEFAULT_TABLE_NAME,
            "REPOSITORY": args.repo,
            "SITE_URL": args.site_url,
            "BRANCH": args.branch,
        },
        role_arn,
    )
    api_arn = create_or_update_function(
        lambda_client,
        DEFAULT_FUNCTION_API,
        build_zip("api.py"),
        "api.lambda_handler",
        {"TABLE_NAME": DEFAULT_TABLE_NAME},
        role_arn,
    )
    account_id = sts.get_caller_identity()["Account"]
    api_id = create_api(api_client, lambda_client, args, api_arn, account_id)
    create_rule(events, lambda_client, args, record_arn, account_id)

    url = f"https://{api_id}.execute-api.{args.region}.amazonaws.com/deployments"
    print()
    print("Dashboard ready")
    print(f"  API URL: {url}")
    print("  Paste it into dashboard/index.html as API_URL, then open")
    print("  the page (or host it anywhere) to see deployments.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
