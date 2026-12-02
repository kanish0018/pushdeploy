# Build step

A push to main starts a build, and the build puts the finished site
live. CodeBuild checks out the pushed commit, builds the site (or
copies it, when there is nothing to build), uploads the finished files
to S3, and tells CloudFront to fetch fresh copies.

## What lives here

- `buildspec.yml` — the build instructions CodeBuild runs: install,
  build, then upload and invalidate.
- `setup.py` — creates the AWS pieces: the CodeBuild service role, the
  CodeBuild project, and the StartBuild permission on the webhook role.
- `tests/test_setup.py` — mocked tests; no real AWS.

## Set up

From the repo root:

```
python build/setup.py --repo kanish0018/pushdeploy \
    --bucket pushdeploy-demo-kanish \
    --distribution-id E1234567890ABC \
    --site-dir demo-site
```

- `--repo` — the GitHub repository to build, as owner/repo.
- `--bucket` — the S3 bucket the finished site goes to.
- `--distribution-id` — optional. Without it the files are uploaded
  but the old cached copies stay until they expire.
- `--site-dir` — the folder inside the repository that holds the
  website. Default is the repository root. The demo site lives in
  `demo-site`, so the demo passes `--site-dir demo-site`.
- `--buildspec` — path of the buildspec inside the repository
  (default `build/buildspec.yml`). If the site lives in a different
  repository from this one, copy `build/buildspec.yml` into that
  repository and pass its path here.

Running setup.py again is safe: if the role or the project already
exists, they are reused and updated.

See what it would do without touching AWS:

```
python build/setup.py --repo kanish0018/pushdeploy \
    --bucket pushdeploy-demo-kanish \
    --distribution-id E1234567890ABC \
    --site-dir demo-site --dry-run
```

## Before the first build: connect GitHub once

CodeBuild needs permission to read your GitHub repositories, and that
connection is made once in the AWS console — this script cannot do it
for you. In the CodeBuild console, create any project with a GitHub
source (or open Settings → Connections) and follow the prompt to
authorise GitHub. Until that is done, builds fail with an error about
source credentials, and that connection is the fix. One connection is
reused by every project after that.

## How the build decides: build or copy

The buildspec looks at the site folder:

- **It has a package.json** — the site is a project that needs
  building. CodeBuild runs `npm ci` (installs exactly what
  `package-lock.json` lists, so the build is the same every time —
  the site repository needs a `package-lock.json` next to its
  `package.json`) and then `npm run build`. The finished site is the
  `dist/` folder the build script writes, and that is what gets
  uploaded.
- **It has no package.json** — the site is plain files already (HTML,
  CSS, images). There is nothing to build, so the site folder itself
  is uploaded as-is. The demo site works this way.

Either way, the upload uses `aws s3 sync --delete`, which also removes
files from the bucket that are no longer in the site — so a deleted
page really disappears.

## Snapshots: one copy per push

Every build also copies the finished files to
`previews/<short commit>/` in the bucket — the same files, under a
folder named after the push. That snapshot is the preview link for
the push (see the dashboard row for it), and it is the source a
rollback copies back from. See `extras/README.md` for both.

## Test it

Push a change to main and watch it arrive:

1. Make a small change to the website repository and push it.
2. In the AWS console, open CodeBuild → Build history. Each push shows
   one build: it checks out the commit, builds the site, uploads the
   files, and invalidates CloudFront. The build logs show each step.
3. In GitHub, the webhook's "Recent Deliveries" tab shows the call
   that started the build: 200 with `"status": "build_started"` and
   the build id.

## Tests

```
python -m unittest discover -s build/tests -v
```

The tests mock boto3, so they make no real AWS calls.
