# Milestone 1 — Deploy a site by hand

Goal: take the `demo-site/` folder in this repo and put it live on the
internet, by hand, so you see S3 and CloudFront working before anything is
automated. Nothing here costs money if you follow the safety step first.

Region for everything below: **ap-south-1 (Mumbai)** — closest to you.

## Step 0 — Safety first (do this before anything else)

1. **MFA on the root user.** Sign in to the AWS console as root, open IAM,
   turn on MFA for the root user, and scan the code with your phone's
   authenticator app. Never sign in as root again after this except for
   billing emergencies.
2. **Budget alarm.** In AWS Budgets, create a budget of $50, alert at $50, send
   the alert to your email. If this alarm ever fires, stop and check.
3. **IAM user for this project.** In IAM, create a user called
   `pushdeploy-admin`. Attach the managed policies `AmazonS3FullAccess` and
   `CloudFrontFullAccess` for now — wide access, but only for this one user
   on your own account, and only while learning. Later milestones narrow
   this down to one scoped policy per piece (least privilege). Create an
   access key for the user only if you want to use the AWS CLI; otherwise
   work in the console as this user.

From here on, work as `pushdeploy-admin`, not as root.

## Step 1 — Create the S3 bucket

1. Open S3 in the console. Create bucket.
2. Name: `pushdeploy-demo-kanish` (bucket names must be globally unique —
   if it is taken, add a number, e.g. `pushdeploy-demo-kanish-01`).
3. Region: ap-south-1. Leave "Block all public access" ON — the bucket
   stays private; CloudFront will be the only reader.
4. Leave everything else default. Create bucket.

## Step 2 — Upload the demo site

1. Open the bucket. Upload the files from `demo-site/` — `index.html`
   and `styles.css` — at the top level of the bucket (not inside a folder).
2. Check the Objects list shows both files.

## Step 3 — Create the CloudFront distribution

1. Open CloudFront. Create distribution.
2. Origin domain: pick your bucket from the list.
3. Origin access: choose **Origin access control settings (OAC)** and
   create a new control setting. This is the lock that says only
   CloudFront may read the bucket.
4. When it warns that the bucket policy needs updating, click
   **Copy policy** and paste it into the bucket policy in S3 (S3 →
   your bucket → Permissions → Bucket policy → Edit). Without this,
   CloudFront cannot read the files.
5. Default root object: `index.html`.
6. Create the distribution. Wait until its status is **Enabled** and it
   shows a domain name like `d111111abcdef8.cloudfront.net` — this takes
   a few minutes the first time.

## Step 4 — Open your live site

Open the distribution domain name in a browser. You should see the
PushDeploy demo page. That is your site, served from S3 through CloudFront,
over HTTPS.

## Step 5 — Change something, see the cache

1. Edit `demo-site/index.html` (change one line of text).
2. Upload the new file to the bucket, overwriting the old one.
3. Open the CloudFront URL again — you will probably still see the OLD
   page. That is the cache: CloudFront kept a copy at the edge.
4. In CloudFront, create an **invalidation** for `/*`. Wait a minute,
   reload — now the new page appears. This is why the deploy engine
   (Milestone 2) must invalidate after every upload.

## Clean up (optional)

If you want to remove everything: delete the CloudFront distribution first
(disable it, wait, then delete), then empty and delete the bucket. The
budget alarm stays on regardless.

## What you just learned

- Files live in S3; nobody can open the bucket directly.
- CloudFront is the only reader, and it serves the world fast over HTTPS.
- A changed file does not appear until you invalidate the cache.
- The deploy engine in Milestone 2 will do exactly these steps — create
  bucket if needed, upload files, invalidate — with one command instead
  of clicks.
