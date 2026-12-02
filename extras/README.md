# Extras

Three extras on top of the core flow: a preview link for every push,
one-click rollback to an earlier deployment, and a custom domain for
the live site.

## What lives here

- `preview.py` — small helpers: the snapshot folder for a push, and
  the preview link for it. Pure functions, no AWS calls.
- `rollback.py` — roll the live site back to an earlier push's
  snapshot.
- `domain.py` — point a domain you own at the CloudFront distribution.
- `tests/test_preview.py`, `tests/test_rollback.py`,
  `tests/test_domain.py` — mocked tests; no real AWS.

The setup scripts need boto3 (the AWS SDK for Python):

```
pip install boto3
```

## How the three fit together

One snapshot per push does double duty. Every build writes its
finished files to `previews/<short commit>/` in the bucket, as well
as to the bucket root. That folder is both the preview link for the
push (`https://<site>/previews/<short commit>/`) and the source a
rollback copies back from. So previews and rollback need no extra
wiring of their own — they come free with the snapshot the build
already writes.

## Preview links

The dashboard shows a "Preview" link on every deployment row: the
site as it looked at that push, even after later pushes went live.
The link is the site URL plus `/previews/` plus the first 7
characters of the commit. See `preview.py` for the exact shape.

## Rollback

Roll the live site back to an earlier push:

```
python extras/rollback.py --commit abc1234 --bucket pushdeploy-demo-kanish \
    --distribution-id E1234567890ABC
```

- `--commit` — the push to go back to (7 characters is enough).
- `--bucket` — the S3 bucket the site lives in.
- `--distribution-id` — optional. Without it the files are restored
  but the old cached copies stay until they expire.
- `--dry-run` — print the plan and stop. Makes zero AWS calls.

Rollback only works for pushes that went through a build, because
only a build writes a snapshot. A manual deploy with the deploy
engine writes no snapshot, so there is nothing to roll back to — use
the deploy engine again to put a folder live by hand instead.

## Custom domain

Point a domain you own at the site:

```
python extras/domain.py --domain example.com \
    --distribution-id E1234567890ABC
```

- `--domain` — a domain you already own. This script cannot invent
  one, and it cannot buy one.
- `--distribution-id` — the CloudFront distribution to serve it.
- `--hosted-zone-id` — optional. If not given, the existing hosted
  zone for the domain is reused, or one is created.
- `--dry-run` — print the plan and stop. Makes zero AWS calls.

The script requests an SSL certificate for the domain (in us-east-1
— CloudFront only accepts certificates from there), creates the DNS
validation records in Route 53, waits for the certificate to be
issued, updates the distribution to serve the domain with the
certificate, and creates the alias record pointing the domain at the
distribution. Running it again is safe: an existing certificate,
hosted zone, or record is reused.

Prerequisites: the CloudFront distribution must exist first, and the
domain's DNS must be managed in Route 53 (if you bought the domain
elsewhere, move its name servers to Route 53 first, or create the
validation record where its DNS lives and point the domain at the
distribution by hand). DNS changes can take a few minutes to reach
every visitor — if the site does not load right away, wait and try
again.

## Tests

```
python -m unittest discover -s extras/tests -v
```

The tests mock boto3, so they make no real AWS calls.
