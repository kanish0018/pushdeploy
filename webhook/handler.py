#!/usr/bin/env python3
"""PushDeploy webhook receiver (an AWS Lambda function).

GitHub calls this function every time someone pushes code. The function
checks the push is genuine, downloads the pushed code, and runs the deploy
engine on it, so a push to main puts the new site live by itself.

How GitHub reaches a Lambda function: GitHub cannot call Lambda directly.
It calls a web address (an API Gateway HTTP API), and API Gateway wakes
the Lambda function up and passes the request along. The event this
function receives is the API Gateway version-2 shape:

  event["body"]            the request body (the push details, as JSON text)
  event["headers"]         the request headers (lowercase names in version 2)
  event["isBase64Encoded"] True when the body arrived base64-encoded

The deployment zip for this function contains handler.py and deploy.py
side by side, so `import deploy` works here.
"""

import base64
import hashlib
import hmac
import io
import json
import os
import tarfile
import tempfile
import urllib.request

import deploy

# GitHub only tells us about pushes to this branch.
MAIN_BRANCH = "refs/heads/main"

# How long the code download may take, in seconds.
DOWNLOAD_TIMEOUT = 30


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


def _download_and_extract(owner, repo, sha):
    """Download one commit from GitHub and unpack it. Returns the folder.

    The download is a "tarball": a single compressed file holding the
    whole repository at that commit, from
    https://codeload.github.com/<owner>/<repo>/tarball/<sha>. Public
    repositories need no login to download it. Inside, the files sit in
    one folder named <owner>-<repo>-<sha>, and that folder is what the
    deploy engine gets. The work happens in /tmp, the scratch folder
    every Lambda function gets (it disappears when the function ends).
    """
    url = f"https://codeload.github.com/{owner}/{repo}/tarball/{sha}"
    workdir = tempfile.mkdtemp(prefix="pushdeploy-")
    request = urllib.request.Request(
        url, headers={"User-Agent": "PushDeploy webhook"}
    )
    with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:
        data = response.read()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        # filter="data" only allows plain files and folders out of the
        # archive — nothing that could write outside the folder.
        archive.extractall(path=workdir, filter="data")
    folders = [path for path in os.listdir(workdir)]
    if len(folders) != 1:
        raise ValueError(f"unexpected tarball contents: {folders}")
    return os.path.join(workdir, folders[0])


def lambda_handler(event, context):
    """The function AWS Lambda calls. `context` is Lambda's own info
    about this run (time left, log group, and so on); we do not need it.
    """
    # 1. The secret has to be set, or nobody can prove they are GitHub.
    secret = os.environ.get("GITHUB_WEBHOOK_SECRET")
    if not secret:
        return _response(
            500, {"status": "error", "error": "GITHUB_WEBHOOK_SECRET is not set"}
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

    # 4. Only pushes to main deploy. A push to any other branch is
    # ignored the same way.
    if payload.get("ref") != MAIN_BRANCH:
        return _response(
            200,
            {
                "status": "ignored",
                "reason": f"not the main branch (got {payload.get('ref')})",
            },
        )

    # 5. Download the pushed code and deploy it.
    full_name = payload["repository"]["full_name"]
    owner, repo = full_name.split("/", 1)
    sha = payload.get("after")
    bucket = os.environ.get("DEPLOY_BUCKET")
    if not bucket:
        return _response(
            500, {"status": "error", "error": "DEPLOY_BUCKET is not set"}
        )
    distribution_id = os.environ.get("DISTRIBUTION_ID") or None
    try:
        folder = _download_and_extract(owner, repo, sha)
        result = deploy.deploy(folder, bucket, distribution_id)
    except Exception as error:  # noqa: BLE001 - Lambda must answer, not crash
        return _response(500, {"status": "error", "error": str(error)})

    # 6. Report what happened, so the GitHub delivery log shows it.
    return _response(
        200,
        {
            "status": "deployed",
            "repository": full_name,
            "sha": sha,
            "uploaded": result["uploaded"],
            "invalidation_id": result["invalidation_id"],
        },
    )
