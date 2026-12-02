#!/usr/bin/env python3
"""PushDeploy webhook receiver (an AWS Lambda function).

GitHub calls this function every time someone pushes code. The function
checks the push is genuine, then starts a CodeBuild build for that
commit, so a push to main builds the site and puts it live by itself.

How GitHub reaches a Lambda function: GitHub cannot call Lambda directly.
It calls a web address (an API Gateway HTTP API), and API Gateway wakes
the Lambda function up and passes the request along. The event this
function receives is the API Gateway version-2 shape:

  event["body"]            the request body (the push details, as JSON text)
  event["headers"]         the request headers (lowercase names in version 2)
  event["isBase64Encoded"] True when the body arrived base64-encoded

The deployment zip for this function contains only handler.py. The
building and deploying happen in CodeBuild, not here: this function's
job is to check the push and start the build.
"""

import base64
import hashlib
import hmac
import json
import os

import boto3

# GitHub only tells us about pushes to this branch.
MAIN_BRANCH = "refs/heads/main"


def _response(status, payload):
    """One shape for every answer: a status code and a JSON body."""
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _verify_signature(secret, body_bytes, signature):
    """True when the signature proves GitHub sent this request.

    GitHub and this function both know the same secret (set in the
    GITHUB_WEBHOOK_SECRET environment variable, never written in code).
    GitHub signs the request body with it and sends the signature in the
    X-Hub-Signature-256 header, as "sha256=<hex>". This function signs the
    body the same way and compares the two. hmac.compare_digest is used
    instead of == because it always takes the same time, so an attacker
    cannot guess the signature one character at a time by timing it.
    """
    if not signature or not signature.startswith("sha256="):
        return False
    expected = hmac.new(
        secret.encode("utf-8"), body_bytes, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest("sha256=" + expected, signature)


def lambda_handler(event, context):
    """The function AWS Lambda calls. `context` is Lambda's own info
    about this run (time left, log group, and so on); we do not need it.
    """
    # 1. The settings have to be set, or nobody can prove they are
    # GitHub and the function would not know which build to start.
    secret = os.environ.get("GITHUB_WEBHOOK_SECRET")
    if not secret:
        return _response(
            500, {"status": "error", "error": "GITHUB_WEBHOOK_SECRET is not set"}
        )
    project = os.environ.get("CODEBUILD_PROJECT")
    if not project:
        return _response(
            500, {"status": "error", "error": "CODEBUILD_PROJECT is not set"}
        )

    # Header names arrive lowercase in the version-2 event, but normalise
    # them anyway so a capitalised header still works.
    headers = {
        key.lower(): value for key, value in event.get("headers", {}).items()
    }

    # 2. Prove the request really came from GitHub. A missing or wrong
    # signature means "do nothing" — answer 401 and stop.
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body_bytes = base64.b64decode(body)
    else:
        body_bytes = body.encode("utf-8")
    if not _verify_signature(secret, body_bytes, headers.get("x-hub-signature-256")):
        return _response(
            401, {"status": "error", "error": "signature missing or wrong"}
        )

    # 3. Only push events matter. GitHub also sends a "ping" when a
    # webhook is first added, and other events we do not care about.
    # Those are not errors — answer 200 and say they were ignored.
    event_type = headers.get("x-github-event", "")
    if event_type != "push":
        return _response(
            200, {"status": "ignored", "reason": f"not a push event (got {event_type})"}
        )

    payload = json.loads(body_bytes)

    # 4. Only pushes to main build. A push to any other branch is
    # ignored the same way.
    if payload.get("ref") != MAIN_BRANCH:
        return _response(
            200,
            {
                "status": "ignored",
                "reason": f"not the main branch (got {payload.get('ref')})",
            },
        )

    # 5. Start a build for this exact commit. sourceVersion is the
    # commit id, so CodeBuild checks out the pushed code and nothing
    # else. The build itself uploads the finished site and clears the
    # cache — this function only starts it and reports the build id.
    full_name = payload["repository"]["full_name"]
    sha = payload.get("after")
    try:
        codebuild = boto3.client("codebuild")
        build = codebuild.start_build(projectName=project, sourceVersion=sha)
    except Exception as error:  # noqa: BLE001 - Lambda must answer, not crash
        return _response(500, {"status": "error", "error": str(error)})

    # 6. Report what happened, so the GitHub delivery log shows it.
    return _response(
        200,
        {
            "status": "build_started",
            "repository": full_name,
            "sha": sha,
            "build_id": build["build"]["id"],
        },
    )
