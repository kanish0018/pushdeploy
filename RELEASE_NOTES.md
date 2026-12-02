# PushDeploy v1.0.0 — release notes

PushDeploy is your own Netlify, built on AWS Free Tier. Push code to
GitHub, and it builds the site and puts it live on the internet. No
servers to manage. No bill — it runs on the AWS Free Tier.

## The flow, in five steps

1. You push code to GitHub.
2. A webhook calls API Gateway, which wakes a Lambda function.
3. The function starts a CodeBuild build, which builds the site.
4. The finished files go to a private S3 bucket, and CloudFront
   serves them worldwide over HTTPS.
5. Every deployment is recorded in DynamoDB and shown on a
   dashboard, with a preview link for every push.

## What is included

- **Deploy engine** — one command puts a folder of website files
  live (`deploy-engine/`).
- **Webhook** — a GitHub push starts a deploy by itself
  (`webhook/`).
- **Build step** — pushed code is built in a clean environment
  before it is deployed (`build/`).
- **Dashboard** — every deployment in one place: commit, time,
  status, live site, preview, and build logs (`dashboard/`).
- **Previews** — every build saves a snapshot, so each push has
  its own preview link.
- **Rollback** — one command puts an earlier push live again
  (`extras/rollback.py`).
- **Custom domain** — point a domain you own at the site, with a
  free SSL certificate (`extras/domain.py`).
- **Concept notes** — plain-words explanations of every piece, in
  `docs/01`–`08`.
- **Architecture diagram** — the whole system on one page
  (`docs/architecture.svg`), drawn from code by
  `docs/make-architecture-diagram.py`.
- **Demo video** — a 20-second walkthrough of the flow
  (`docs/demo.mp4`).

## Before you use it

- An AWS account, with the $50 budget alarm set first (see the
  hand-deploy guide in `docs/02-hand-deploy-guide.md`).
- **CloudFront account verification**: AWS must verify the account
  before any CloudFront distribution can be created. Until that is
  done, there is no live URL, and the setup scripts that need a
  distribution or a site URL wait. This is an AWS rule, not a bug.
- **GitHub connection in the CodeBuild console**: CodeBuild needs
  permission to read GitHub repositories, made once in the AWS
  console (see `build/README.md`).
- A domain you own, if you want the custom-domain step — the script
  cannot buy one.

## Quickstart

Deploy a folder by hand:

```
pip install -r deploy-engine/requirements.txt
python deploy-engine/deploy.py demo-site/ --bucket pushdeploy-demo-kanish --distribution-id E1234567890
```

Set up the full flow (webhook, build, dashboard) with the setup
scripts in `webhook/`, `build/`, and `dashboard/` — each has a
`--dry-run` flag that shows what it would do without touching AWS.

Try the live demo: change one line in `demo-site/index.html`, push
to main, and watch the live page change about a minute later. The
live demo needs the CloudFront distribution to exist first.

## Tests

54 tests across the project, all passing — including 6 checks for
the diagram and the demo video. Every test mocks AWS, so nothing
here touches a real account.
