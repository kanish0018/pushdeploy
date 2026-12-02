#!/usr/bin/env python3
"""Roll the live site back to an earlier push.

One command puts an earlier version of the site live again:

    python extras/rollback.py --commit abc1234 --bucket pushdeploy-demo-kanish

What it does, in order:
  1. Checks the snapshot for that push exists: previews/<short commit>/
     in the bucket. If nothing is there, it stops with a clear error
     and changes nothing.
  2. Copies the snapshot back to the bucket root, so the live site is
     that push's files again.
  3. Deletes live files that are not in the snapshot (the --delete
     behaviour), so a page that was removed since that push really
     disappears instead of lingering.
  4. If you pass a CloudFront distribution id, tells CloudFront to
     throw away its old cached copies, so visitors see the rolled-back
     site.

Rollback only works for pushes that went through a build, because
only a build writes a snapshot. A manual deploy with the deploy
engine writes no snapshot, so there is nothing to roll back to —
use the deploy engine again to put a folder live by hand instead.
"""

import argparse
import sys
import uuid

import boto3
from botocore.exceptions import ClientError

# The AWS region everything lives in. ap-south-1 is Mumbai, closest to India.
REGION = "ap-south-1"

# The folder inside the bucket that holds one snapshot per push.
# Snapshot folders are never touched by a rollback's --delete step:
# only the live files at the bucket root are managed.
SNAPSHOT_PREFIX = "previews/"


def preview_path(commit):
    """The snapshot folder for a push: previews/<first 7 chars of the commit>."""
    return f"{SNAPSHOT_PREFIX}{commit[:7]}"


def _list_keys(s3, bucket, prefix):
    """Every object key under a prefix, following all pages."""
    keys = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            keys.append(obj["Key"])
    return keys


def rollback(bucket, commit, distribution_id=None, dry_run=False):
    """Roll the bucket root back to one push's snapshot. Returns a summary.

    With dry_run=True, nothing is sent to AWS at all — no client is
    even created — it only prints what it would do.
    """
    snapshot = preview_path(commit) + "/"

    if dry_run:
        print(f"[dry run] Would check for the snapshot: {snapshot}")
        print(f"[dry run] Would copy it back to the root of bucket {bucket},")
        print("[dry run]   deleting live files that are not in the snapshot.")
        if distribution_id:
            print(f"[dry run] Would invalidate /* on distribution {distribution_id}.")
        else:
            print("[dry run] No distribution id given, so no invalidation would happen.")
        print("[dry run] Nothing was sent to AWS.")
        return {
            "bucket": bucket,
            "commit": commit,
            "snapshot": snapshot,
            "copied": 0,
            "deleted": 0,
            "invalidation_id": None,
            "dry_run": True,
        }

    s3 = boto3.client("s3", region_name=REGION)

    # 1. The snapshot has to exist. A push with no snapshot — it was
    # deployed by hand, or the commit id is wrong — is an error, not
    # an empty rollback.
    snapshot_keys = _list_keys(s3, bucket, snapshot)
    if not snapshot_keys:
        raise ValueError(
            f"no snapshot for commit {commit} in bucket {bucket}: "
            f"nothing under {snapshot}. Only pushes that went through "
            "a build write a snapshot — a manual deploy does not."
        )

    # 2. Copy every snapshot file back to the root. The key is the
    # snapshot key with the snapshot folder cut off the front, so
    # previews/abc1234/index.html becomes index.html again.
    copied = set()
    for key in snapshot_keys:
        root_key = key[len(snapshot):]
        if not root_key:
            continue
        s3.copy_object(
            Bucket=bucket,
            CopySource={"Bucket": bucket, "Key": key},
            Key=root_key,
        )
        print(f"Restored: {root_key}")
        copied.add(root_key)

    # 3. --delete: remove live files the snapshot does not have. The
    # snapshots folder itself is never in this list.
    live_keys = [
        key
        for key in _list_keys(s3, bucket, "")
        if not key.startswith(SNAPSHOT_PREFIX)
    ]
    to_delete = [key for key in live_keys if key not in copied]
    # delete_objects takes at most 1000 keys per call.
    for i in range(0, len(to_delete), 1000):
        batch = to_delete[i:i + 1000]
        s3.delete_objects(
            Bucket=bucket,
            Delete={"Objects": [{"Key": key} for key in batch]},
        )
    for key in to_delete:
        print(f"Removed: {key}")

    # 4. Tell CloudFront to fetch fresh copies, so the rolled-back
    # site is what visitors see.
    invalidation_id = None
    if distribution_id:
        cloudfront = boto3.client("cloudfront")
        response = cloudfront.create_invalidation(
            DistributionId=distribution_id,
            InvalidationBatch={
                "Paths": {"Quantity": 1, "Items": ["/*"]},
                "CallerReference": str(uuid.uuid4()),
            },
        )
        invalidation_id = response["Invalidation"]["Id"]
        print(f"Invalidation created: {invalidation_id}")

    print()
    print("Rollback summary")
    print(f"  Bucket: {bucket}")
    print(f"  Rolled back to commit: {commit} (snapshot {snapshot})")
    print(f"  Files restored: {len(copied)}")
    print(f"  Files removed: {len(to_delete)}")
    if invalidation_id:
        print(f"  Invalidation: {invalidation_id}")
        print(f"  Live at: https://{distribution_id}.cloudfront.net")
    else:
        print("  No invalidation (no distribution id given).")
    return {
        "bucket": bucket,
        "commit": commit,
        "snapshot": snapshot,
        "copied": len(copied),
        "deleted": len(to_delete),
        "invalidation_id": invalidation_id,
        "dry_run": False,
    }


def main(argv=None):
    """Read the command line and run the rollback."""
    parser = argparse.ArgumentParser(
        description="Roll the live site back to an earlier push's snapshot."
    )
    parser.add_argument(
        "--commit",
        required=True,
        help="commit to roll back to, e.g. abc1234 (7 characters is enough)",
    )
    parser.add_argument(
        "--bucket",
        required=True,
        help="S3 bucket name, e.g. pushdeploy-demo-kanish",
    )
    parser.add_argument(
        "--distribution-id",
        default=None,
        help="CloudFront distribution id, e.g. E1234567890ABC. "
        "If given, CloudFront is told to fetch fresh copies after the rollback.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would happen without touching AWS at all",
    )
    args = parser.parse_args(argv)

    try:
        rollback(args.bucket, args.commit, args.distribution_id, args.dry_run)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
