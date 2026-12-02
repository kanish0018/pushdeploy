# The deploy engine: one command puts a folder live

Plain words. Every term is explained the first time it appears.

## The big idea first

Deploying a website by hand is a list of clicks: create a bucket, upload
files, tell CloudFront to fetch fresh copies. The deploy engine is that
same list, written as code, so one command does it all:

```
python deploy-engine/deploy.py demo-site/ --bucket pushdeploy-demo-kanish
```

It lives in `deploy-engine/` and is written in Python, using boto3 — the
library that talks to AWS for us.

## Sync: uploading a whole folder

"Sync" just means "make the bucket match the folder". The engine walks
through the folder, finds every file, and uploads each one. A file's path
inside the folder becomes its name in the bucket: `demo-site/images/logo.png`
is stored as `images/logo.png`. That name is called a **key**.

It also guesses each file's type — HTML, CSS, image — and tells S3, so the
browser knows what it is downloading. A file whose type cannot be guessed
gets a generic type instead of breaking the upload.

## Creating the bucket if it is missing

Before uploading, the engine asks AWS "does this bucket exist?" (that check
is called a **head request** — it asks for the bucket's details without
downloading anything). If AWS answers "no such bucket", the engine creates
it: in ap-south-1, private, with public access blocked on all four settings.

Creating it here instead of by hand matters because the engine is the part
that runs on every deploy. If the bucket is ever deleted, the next deploy
just makes a fresh one instead of failing.

## Why the bucket stays private

The bucket is never opened to the internet. Nobody can type the bucket's
address into a browser and download the files. Only CloudFront is allowed
to read it, through the rule called Origin Access Control from the earlier
note. That is why the engine blocks public access when it creates a bucket:
a public bucket would let anyone read (or, with the wrong settings, write)
your files.

## Cache invalidation: telling CloudFront to fetch fresh copies

CloudFront keeps copies of your files at servers near your visitors — that
is the **cache**, and it is what makes the site fast. But the cache is also
why uploading a new file does not change the site immediately: visitors
keep getting the old copy until it expires.

An **invalidation** is the fix. It tells CloudFront "throw away the copies
you have and fetch fresh ones". The engine invalidates `/*`, which means
every path on the site, not just one file. Without it, a deploy could look
like it did nothing. With it, the new version is live within a minute or
two. The `--distribution-id` flag is optional: without it, files are still
uploaded, but the old cached copies stay until they expire on their own.

## Where credentials come from

The engine never contains a password or a key. boto3 finds credentials the
usual way, in this order: environment variables, the `~/.aws/credentials`
file, or an IAM role when the code runs on AWS itself. Locally, that means
signing in as the `pushdeploy-admin` IAM user and letting boto3 read the
key from the credentials file. Nothing secret is ever written into the
code or committed to the repo.

## Dry run: seeing the plan before doing it

`--dry-run` prints exactly what the command would do — which bucket, which
files, whether it would invalidate — and then stops. It makes zero AWS
calls; it does not even create a connection. It is the safe way to check a
deploy before running it for real.

## How the engine fits into PushDeploy

Right now the engine is run by a person, from a terminal. Later, the same
steps run by themselves: a GitHub push wakes up a Lambda function, which
calls this engine (or the same code inside it) with the built files. The
engine does not know or care who called it — a person typing a command or a
webhook firing — which is exactly why it is written as a small, separate
piece.
