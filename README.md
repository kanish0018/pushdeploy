# PushDeploy — your own Netlify, on AWS

Push code to GitHub. PushDeploy builds it and puts it live on the internet.
No servers to manage. No bill — it runs on the AWS Free Tier.

## What it does

A developer connects a GitHub repository, pushes code, and PushDeploy:

1. hears the push through a GitHub webhook,
2. builds the site in a clean environment,
3. uploads the finished files to S3,
4. serves them worldwide through CloudFront, over HTTPS,
5. records the deployment and shows it on a dashboard, with a preview link
   for every push and one-click rollback.

## Usage

Deploy a folder of website files with one command:

```
pip install -r deploy-engine/requirements.txt
python deploy-engine/deploy.py demo-site/ --bucket pushdeploy-demo-kanish --distribution-id E1234567890
```

The files go to the private S3 bucket, and CloudFront is told to fetch
fresh copies, so the new version is live. `--distribution-id` is optional —
without it the files are uploaded but the old cached copies stay until they
expire. Add `--dry-run` to see what the command would do without touching
AWS. See [deploy-engine/README.md](deploy-engine/README.md) for the full
flags.

## Architecture

![Architecture diagram](docs/architecture.svg)

```
GitHub push → webhook → API Gateway → Lambda → CodeBuild
                                                        ↓
Dashboard ← DynamoDB ← deploy record        S3 (files) → CloudFront → visitor
```

- **GitHub** — where the code lives; the webhook says "new code".
- **API Gateway** — the front door the webhook calls.
- **Lambda** — the worker; wakes up on events, sleeps the rest of the time.
- **CodeBuild** — the builder; runs `npm install` + `npm run build` in a clean room.
- **S3** — the storage; holds the finished website files. The bucket stays private.
- **CloudFront** — the delivery; serves the files fast, worldwide, over HTTPS.
- **DynamoDB** — the notebook; records every deployment.
- **Route 53 + ACM** — your own domain name and a free SSL certificate.
- **IAM** — the keys; each piece gets only the permission it needs.

## Demo

[Watch the 20-second demo video](docs/demo.mp4) — push, build, live,
dashboard, one caption at a time.

Or run the live demo yourself, in three steps:

1. Change one line in `demo-site/index.html`.
2. Push to main.
3. Watch the live page change about a minute later.

The live demo needs the CloudFront distribution to exist first (see
the hand-deploy guide) — until the account is verified, there is no
live URL to watch change.

## Concepts

Short concept notes in `docs/` — plain words, no jargon
without an explanation. Start with:

- [01 — S3, CloudFront, and IAM](docs/01-s3-cloudfront-iam.md)
- [02 — Deploy a site by hand](docs/02-hand-deploy-guide.md)
- [03 — The deploy engine](docs/03-deploy-engine.md)
- [04 — The webhook: a GitHub push starts a deploy by itself](docs/04-webhook.md)
- [05 — The build step: pushed code is built, then deployed](docs/05-build-step.md)
- [06 — The dashboard: every deployment in one place](docs/06-dashboard.md)
- [07 — The extras: previews, rollback, and your own domain](docs/07-extras.md)
- [08 — Shipping: README, diagram, demo, and release](docs/08-shipping.md)

## Cost

Designed for the AWS Free Tier. Before anything else, set the $50 budget alarm
(see the hand-deploy guide). If the alarm ever fires, stop and check — nothing
here should cost money at this scale.
