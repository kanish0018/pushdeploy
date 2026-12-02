#!/usr/bin/env python3
"""Record a CodeBuild build in the deployments table.

An EventBridge rule wakes this function up every time a CodeBuild build
changes state. The function reads the build details out of the event
and writes one record per build into a DynamoDB table, so the dashboard
can show every deployment without asking CodeBuild each time.

The event arrives in the "CodeBuild Build State Change" shape:

  event["time"]                  when the state changed, e.g. 2026-12-02T14:00:00Z
  event["detail"]["build-id"]    the build, as an ARN
  event["detail"]["build-status"] SUCCEEDED, FAILED, STOPPED, IN_PROGRESS...
  event["detail"]["project-name"] the CodeBuild project
  event["detail"]["additional-information"]["source-version"]  the commit id
  event["detail"]["additional-information"]["logs"]["deep-link"]  the build log URL

Settings come from environment variables, set by dashboard/setup.py:
  TABLE_NAME   the DynamoDB table to write to (required)
  SITE_URL     the live site address, e.g. https://d123.cloudfront.net (required)
  REPOSITORY   the GitHub repository, e.g. kanish0018/pushdeploy
  BRANCH       the branch being built (default "main")

The table name and the site URL have to be set: without the table there
is nowhere to write, and without the site URL the record would point
nowhere. If either is missing, the function answers with an error and
writes nothing.
"""

import os

import boto3

# Statuses after which a build will not change again. IN_PROGRESS is
# the only status that is not terminal: a build that is running may
# still succeed or fail later.
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "STOPPED", "FAULT", "TIMED_OUT"}


def lambda_handler(event, context):
    """The function AWS Lambda calls. `context` is Lambda's own info
    about this run (time left, log group, and so on); we do not need it.
    The return value is only written to the function's logs — nothing
    reads it — so it is a plain dictionary, not an HTTP answer.
    """
    # 1. The settings have to be set, or there is nothing useful to do.
    table_name = os.environ.get("TABLE_NAME")
    if not table_name:
        return {"status": "error", "error": "TABLE_NAME is not set"}
    site_url = os.environ.get("SITE_URL")
    if not site_url:
        return {"status": "error", "error": "SITE_URL is not set"}

    # 2. Read the build out of the event.
    detail = event.get("detail", {})
    build_id = detail.get("build-id")
    if not build_id:
        return {"status": "error", "error": "event has no build-id"}
    status = detail.get("build-status", "")
    info = detail.get("additional-information", {})
    commit = info.get("source-version", "")
    log_url = info.get("logs", {}).get("deep-link", "")
    event_time = event.get("time", "")

    # The preview link for this push: the snapshot the build wrote
    # under previews/<short commit id>/. An empty commit means there
    # is no snapshot to point at, so there is no preview link.
    # Same shape as extras/preview.py, kept here so this function
    # stays self-contained (its deployment zip holds only this file).
    preview_url = (
        site_url.rstrip("/") + "/previews/" + commit[:7] if commit else ""
    )

    # 3. Keep what the table already knows about this build. A build
    # sends several events over its life — one when it starts, one when
    # it finishes — and the record is built up from all of them: the
    # start event sets started_at, the finish event sets finished_at,
    # and neither one throws the other's time away.
    try:
        table = boto3.resource("dynamodb").Table(table_name)
        existing = table.get_item(Key={"build_id": build_id}).get("Item") or {}
        record = {
            "build_id": build_id,
            "repository": os.environ.get("REPOSITORY", ""),
            "commit": commit,
            "branch": os.environ.get("BRANCH", "main"),
            "status": status,
            "started_at": existing.get("started_at", ""),
            "finished_at": existing.get("finished_at", ""),
            "log_url": log_url,
            "site_url": site_url,
            "preview_url": preview_url,
        }
        if status == "IN_PROGRESS":
            record["started_at"] = event_time
        elif status in TERMINAL_STATUSES:
            record["finished_at"] = event_time
        table.put_item(Item=record)
    except Exception as error:  # noqa: BLE001 - Lambda must answer, not crash
        return {"status": "error", "error": str(error)}

    return {"status": "recorded", "build_id": build_id, "build_status": status}
