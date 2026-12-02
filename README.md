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

## Architecture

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
- **Route 53 + ACM** — later: your own domain name and a free SSL certificate.
- **IAM** — the keys; each piece gets only the permission it needs.

## Concepts

Short concept notes in `docs/` — plain words, no jargon
without an explanation. Start with:

- [01 — S3, CloudFront, and IAM](docs/01-s3-cloudfront-iam.md)
- [02 — Deploy a site by hand](docs/02-hand-deploy-guide.md)

## Cost

Designed for the AWS Free Tier. Before anything else, set the $50 budget alarm
(see the hand-deploy guide). If the alarm ever fires, stop and check — nothing
here should cost money at this scale.
