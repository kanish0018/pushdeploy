# Webhook

A GitHub push starts a deploy by itself. GitHub calls a web address, the
address wakes a Lambda function, and the function downloads the pushed
code and runs the deploy engine on it.

## What lives here

- `handler.py` — the Lambda function. Checks the signature, ignores
  anything that is not a push to main, downloads the commit, deploys it.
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
python webhook/setup.py --bucket pushdeploy-demo-kanish \
    --distribution-id E1234567890ABC \
    --webhook-secret 'paste-the-secret-here'
```

The script prints the webhook URL at the end. `--distribution-id` is
optional — without it the files are uploaded but the old cached copies
stay until they expire. Running setup.py again is safe: if the role or
the function already exists, they are reused and updated.

See what it would do without touching AWS:

```
python webhook/setup.py --bucket pushdeploy-demo-kanish \
    --distribution-id E1234567890ABC \
    --webhook-secret 'paste-the-secret-here' --dry-run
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
   it downloads the commit, deploys it, and logs the files uploaded
   and the invalidation id.
3. In GitHub, the webhook's "Recent Deliveries" tab shows every call
   and the response: 200 with `"status": "deployed"` on success,
   401 if the signature was wrong, 200 with `"status": "ignored"`
   for a ping or a push to another branch.

## Tests

```
python -m unittest discover -s webhook/tests -v
```

The tests mock urllib and the deploy engine, so they make no real AWS
or network calls.
