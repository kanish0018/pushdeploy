#!/usr/bin/env python3
"""List deployments for the dashboard.

A Lambda function behind GET /deployments. It reads the deployments
table, newest first, and returns the latest 20 records as JSON.

No login is needed to call it: the table only holds deployment records
(commit, status, times, links) — nothing secret. The answer carries an
Access-Control-Allow-Origin header, so the dashboard page can call it
from any address, including a file opened straight from disk.

The table has no sort key, so "newest first" is done here, in code:
read every record, sort by when the build started, take the first 20.
That is fine while the table holds tens or hundreds of builds. If it
ever held thousands, the fix would be a sort key on the table (a
timestamp) and a query instead of a scan — but that is a later change,
not this one.
"""

import json
import os

import boto3

# How many deployments the dashboard shows at most.
LIMIT = 20


def _response(status, payload):
    """One shape for every answer: a status code and a JSON body."""
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps(payload),
    }


def lambda_handler(event, context):
    """The function AWS Lambda calls. `context` is Lambda's own info
    about this run (time left, log group, and so on); we do not need it.
    """
    table_name = os.environ.get("TABLE_NAME")
    if not table_name:
        return _response(
            500, {"status": "error", "error": "TABLE_NAME is not set"}
        )

    try:
        table = boto3.resource("dynamodb").Table(table_name)
        items = table.scan().get("Items", [])
    except Exception as error:  # noqa: BLE001 - Lambda must answer, not crash
        return _response(500, {"status": "error", "error": str(error)})

    # Newest first. A record with no start time sorts as the oldest,
    # so it falls to the end of the list instead of the top.
    items.sort(key=lambda item: item.get("started_at") or "", reverse=True)
    return _response(200, {"deployments": items[:LIMIT]})
