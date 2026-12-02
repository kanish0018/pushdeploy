# Webhook

A GitHub push starts a build by itself. GitHub calls a web address, the
address wakes a Lambda function, and the function checks the push is
genuine and starts a CodeBuild build for that commit. The build builds
the site and puts it live.

## What lives here

- `handler.py` — the Lambda function. Checks the signature, ignores
  anything that is not a push to main, starts a CodeBuild build.
- `setup.py` — creates the AWS pieces: the IAM role, the Lambda
  function, and the HTTP API with a POST /webhook route.
- `requirements.txt` — boto3, the AWS SDK for Python.
- `tests/test_handler.py` — mocked tests; no real AWS or network.

## Set up

From the repo root. The secret is the shared password between GitHub
and this function — generate one first:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

Then create everything in AWS:

```
python webhook/setup.py --webhook-secret 'paste-the-secret-here' \
    --project-name pushdeploy-build
```

`--project-name` is the CodeBuild project the function starts a build
on (created by `build/setup.py`). The script prints the webhook URL at
the end. Running setup.py again is safe: if the role or the function
already exists, they are reused and updated.

See what it would do without touching AWS:

```
python webhook/setup.py --webhook-secret 'paste-the-secret-here' \
    --project-name pushdeploy-build --dry-run
```

## Add the webhook in GitHub

In the repository on GitHub: Settings → Webhooks → Add webhook.

- **Payload URL:** the URL setup.py printed.
- **Content type:** application/json.
- **Secret:** the same value you passed as `--webhook-secret`.
- **Which events:** just the push event.
- **Active:** checked.

GitHub sends a "ping" event as soon as you save it. The function
answers 200 and ignores it — that is normal, and it proves the address
works.

## Test it

Push a change to main and watch it arrive:

1. Make a small change to the website repository and push it.
2. In the AWS console, open the Lambda function
   `pushdeploy-webhook` → Monitor → Logs. Each push shows one run:
   it checks the signature and starts a build, and logs the build id.
   Then open CodeBuild → Build history to watch the build itself:
   it checks out the commit, builds the site, uploads the files, and
   invalidates CloudFront.
3. In GitHub, the webhook's "Recent Deliveries" tab shows every call
   and the response: 200 with `"status": "build_started"` on success,
   401 if the signature was wrong, 200 with `"status": "ignored"`
   for a ping or a push to another branch.

## Tests

```
python -m unittest discover -s webhook/tests -v
```

The tests mock boto3, so they make no real AWS calls.
