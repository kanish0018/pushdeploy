# Deploy engine

One command puts a folder of website files live on AWS: the files are
uploaded to a private S3 bucket, and CloudFront is told to fetch fresh
copies, so the new version is what visitors see.

## Install

```
pip install -r requirements.txt
```

## Run

From the repo root:

```
python deploy-engine/deploy.py demo-site/ --bucket pushdeploy-demo-kanish
```

With a CloudFront distribution, so the new version goes live immediately:

```
python deploy-engine/deploy.py demo-site/ --bucket pushdeploy-demo-kanish \
    --distribution-id E1234567890ABC
```

See what it would do without touching AWS:

```
python deploy-engine/deploy.py demo-site/ --bucket pushdeploy-demo-kanish \
    --distribution-id E1234567890ABC --dry-run
```

## Flags

- `folder` — the folder of website files to upload (required). Files keep
  their relative paths: `demo-site/images/logo.png` is stored as
  `images/logo.png` in the bucket.
- `--bucket` — the S3 bucket name (required). If the bucket does not exist,
  it is created in ap-south-1, private, with public access blocked.
- `--distribution-id` — a CloudFront distribution id (optional). If given,
  an invalidation for `/*` is created after the upload, so CloudFront
  fetches fresh copies of every file.
- `--dry-run` — print the plan and stop. Makes zero AWS calls.

## Credentials

Never hardcoded. boto3 finds them in this order: environment variables
(`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`), the `~/.aws/credentials`
file, or an IAM role when this runs on AWS. For local use, sign in as the
`pushdeploy-admin` IAM user and use its access key, or run
`aws configure` once and let boto3 read the file it writes.

## Tests

```
python -m unittest discover -s deploy-engine/tests -v
```

The tests mock boto3, so they make no real AWS calls.
