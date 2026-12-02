#!/usr/bin/env python3
"""PushDeploy deploy engine.

One command puts a folder of website files live on AWS:

    python deploy.py demo-site/ --bucket pushdeploy-demo-kanish

What it does, in order:
  1. Makes sure the S3 bucket exists (creates it, private, if it does not).
  2. Uploads every file in the folder to the bucket.
  3. If you pass a CloudFront distribution id, tells CloudFront to throw
     away its old cached copies, so visitors see the new files.

Credentials are never written in this file. boto3 finds them the usual way:
environment variables, the ~/.aws/credentials file, or an IAM role when this
runs on AWS. See deploy-engine/README.md.
"""

import argparse
import mimetypes
import sys
import uuid
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

# The AWS region everything lives in. ap-south-1 is Mumbai, closest to India.
REGION = "ap-south-1"


def collect_files(folder):
    """Walk a folder and return (local path, bucket key) for every file.

    The key is the file's path relative to the folder, so a file at
    demo-site/images/logo.png is stored in the bucket as images/logo.png.
    Forward slashes are used because S3 keys always use them.
    """
    folder = Path(folder)
    files = []
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            key = path.relative_to(folder).as_posix()
            files.append((path, key))
    return files


def bucket_exists(s3, bucket):
    """True if the bucket already exists, False if AWS says it is missing."""
    try:
        s3.head_bucket(Bucket=bucket)
        return True
    except ClientError as error:
        # 404 means "no such bucket". Any other error is real trouble,
        # so let it bubble up instead of guessing.
        if error.response["Error"]["Code"] == "404":
            return False
        raise


def create_bucket(s3, bucket):
    """Create a private bucket, with public access blocked on all four settings.

    "Block public access" means nobody on the internet can open the bucket
    directly. Only CloudFront is allowed to read it, through a rule called
    Origin Access Control. The bucket is created in REGION.
    """
    s3.create_bucket(
        Bucket=bucket,
        CreateBucketConfiguration={"LocationConstraint": REGION},
    )
    s3.put_public_access_block(
        Bucket=bucket,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )


def invalidate(cloudfront, distribution_id):
    """Tell CloudFront to throw away its cached copies of everything.

    CloudFront keeps copies of files at servers near visitors (the "cache").
    After new files are uploaded, the old copies would keep being served
    until they expire. An invalidation for /* says: fetch fresh copies of
    every path, right now. Returns the invalidation id AWS gives it.
    """
    response = cloudfront.create_invalidation(
        DistributionId=distribution_id,
        InvalidationBatch={
            # "/*" means every path on the site, not just one file.
            "Paths": {"Quantity": 1, "Items": ["/*"]},
            # A unique label so AWS can tell this invalidation apart from
            # any other one. A random id works fine.
            "CallerReference": str(uuid.uuid4()),
        },
    )
    return response["Invalidation"]["Id"]


def deploy(folder, bucket, distribution_id=None, dry_run=False):
    """Run a deploy. Returns a summary dictionary.

    With dry_run=True, nothing is sent to AWS at all — no client is even
    created — it only prints what it would do.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f"folder not found: {folder}")

    files = collect_files(folder)

    if dry_run:
        print(f"[dry run] Would use bucket: {bucket}")
        print("[dry run] Would create the bucket if it does not exist "
              f"(private, public access blocked, region {REGION}).")
        for _, key in files:
            print(f"[dry run] Would upload: {key}")
        if distribution_id:
            print(f"[dry run] Would invalidate /* on distribution {distribution_id}.")
        else:
            print("[dry run] No distribution id given, so no invalidation would happen.")
        print(f"[dry run] {len(files)} file(s) in total. Nothing was sent to AWS.")
        return {
            "bucket": bucket,
            "uploaded": len(files),
            "invalidation_id": None,
            "dry_run": True,
        }

    s3 = boto3.client("s3", region_name=REGION)

    if not bucket_exists(s3, bucket):
        print(f"Bucket {bucket} does not exist yet — creating it.")
        create_bucket(s3, bucket)
    else:
        print(f"Bucket {bucket} already exists.")

    uploaded = 0
    for local_path, key in files:
        # Guess the file type (text/html, text/css, image/png...) so the
        # browser knows what it is downloading. Unknown files get a generic
        # type instead of crashing.
        content_type, _ = mimetypes.guess_type(str(local_path))
        s3.upload_file(
            str(local_path),
            bucket,
            key,
            ExtraArgs={"ContentType": content_type or "application/octet-stream"},
        )
        print(f"Uploaded: {key}")
        uploaded += 1

    invalidation_id = None
    if distribution_id:
        cloudfront = boto3.client("cloudfront")
        invalidation_id = invalidate(cloudfront, distribution_id)
        print(f"Invalidation created: {invalidation_id}")

    print()
    print("Deploy summary")
    print(f"  Bucket: {bucket}")
    print(f"  Files uploaded: {uploaded}")
    if invalidation_id:
        print(f"  Invalidation: {invalidation_id}")
        print(f"  Live at: https://{distribution_id}.cloudfront.net")
    else:
        print("  No invalidation (no distribution id given).")
    return {
        "bucket": bucket,
        "uploaded": uploaded,
        "invalidation_id": invalidation_id,
        "dry_run": False,
    }


def main(argv=None):
    """Read the command line and run the deploy."""
    parser = argparse.ArgumentParser(
        description="Put a folder of website files live on AWS (S3 + CloudFront)."
    )
    parser.add_argument(
        "folder",
        help="folder of website files to upload, e.g. demo-site/",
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
        "If given, CloudFront is told to fetch fresh copies after the upload.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would happen without touching AWS at all",
    )
    args = parser.parse_args(argv)

    try:
        deploy(args.folder, args.bucket, args.distribution_id, args.dry_run)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
