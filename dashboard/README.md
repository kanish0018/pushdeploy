# Dashboard

Every deployment in one place: which commit, when, whether it worked,
the live site link, and the build logs.

## What lives here

- `record.py` — the Lambda function EventBridge wakes up when a build
  changes state. It writes one record per build into DynamoDB.
- `api.py` — the Lambda function behind GET /deployments. It returns
  the latest 20 records, newest first, as JSON.
- `setup.py` — creates the AWS pieces: the DynamoDB table, the two
  Lambda functions, the HTTP API, and the EventBridge rule.
- `index.html` — the dashboard page. Fetches the API and renders the
  deployments as a list. No framework, plain HTML, CSS and JavaScript.
- `requirements.txt` — boto3, the AWS SDK for Python.
- `tests/test_record.py` and `tests/test_api.py` — mocked tests; no
  real AWS.

## How it works

Push to main. The webhook starts a build. CodeBuild runs it and, each
time the build changes state (starts, succeeds, fails), it sends an
event. EventBridge catches the event and calls the record function,
which writes the build into the DynamoDB table. The dashboard page
asks the api function for the latest records and shows them.

## Set up

From the repo root:

```
python dashboard/setup.py --repo kanish0018/pushdeploy \
    --site-url https://d1234567890abc.cloudfront.net
```

- `--repo` — the GitHub repository being built, as owner/repo.
- `--site-url` — the live site address (the CloudFront address). The
  record function needs it: without it, a deployment record would
  point nowhere. If the distribution does not exist yet, run setup
  again later with the real URL — re-running is safe and updates the
  function.
- `--project-name` — the CodeBuild project to watch
  (default `pushdeploy-build`).
- `--branch` — the branch being built (default `main`).

Running setup.py again is safe: if the table, role, functions, API or
rule already exist, they are reused and updated.

See what it would do without touching AWS:

```
python dashboard/setup.py --repo kanish0018/pushdeploy \
    --site-url https://d1234567890abc.cloudfront.net --dry-run
```

## Point the page at the API

setup.py prints an API URL at the end. Open `index.html` and paste
it in as `API_URL` at the top of the script:

```
const API_URL = "https://abc123.execute-api.ap-south-1.amazonaws.com/deployments";
```

Then open the page in a browser, or host it anywhere (it is a plain
static file — the demo bucket works). Until the URL is replaced, the
page says so instead of loading anything.

## Test it

Push a change to main and watch a row appear:

1. Make a small change to the website repository and push it.
2. In the AWS console, open DynamoDB → Tables →
   pushdeploy-deployments → Explore table items. A record appears
   when the build starts, and its status changes to SUCCEEDED when
   the build finishes.
3. Open `index.html`. The new deployment shows at the top, with the
   commit, the time, a green badge, a link to the live site, a link
   to the preview of that push, and a link to the build logs.
4. The API on its own: open the API URL in a browser — it returns the
   latest 20 deployments as JSON.

## Tests

```
python -m unittest discover -s dashboard/tests -v
```

The tests mock boto3, so they make no real AWS calls.
