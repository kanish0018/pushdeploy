# Milestone 1 — Concepts: S3, CloudFront, and IAM

Plain words. Every term is explained the first time it appears.

## The big idea first

A website is files. When you open a website, your browser downloads files
(HTML, CSS, JavaScript, images) from some computer and shows them to you.
PushDeploy is a machine that takes your files and puts them where any
browser in the world can download them — fast, and over a secure connection.

Three AWS services do that job. One stores, one delivers, one guards.

## S3 — the storage

S3 (Simple Storage Service) is a hard drive in the cloud.

- A **bucket** is a folder in S3. It has a name that must be unique across
  all of AWS — nobody else in the world can have a bucket with the same name.
- An **object** is a file inside a bucket. Every file you upload becomes an
  object with a name (called a **key**), like `index.html` or `images/logo.png`.
- S3 stores as much as you want and never loses a file — it keeps several
  copies in different places automatically.

Two ways to serve a website from S3:

1. **Static website hosting** — the bucket itself answers browser requests.
   Simple, but the files are public and there is no HTTPS by default.
2. **Private bucket + CloudFront** — the bucket stays locked. Only CloudFront
   is allowed to read it. This is what PushDeploy uses: safer, faster, and
   HTTPS comes free. The lock is called **OAC** (Origin Access Control) —
   it is just a rule that says "only CloudFront may open this bucket".

For Milestone 1 you will upload the demo site to a bucket by hand and see
both ideas: the files sitting in S3, and CloudFront serving them.

## CloudFront — the delivery

CloudFront is a **CDN** (Content Delivery Network). It copies your files to
servers all over the world, called **edge locations**. When someone opens
your site, they download the files from the nearest edge server instead of
from one far-away place — so the site loads fast everywhere.

- A **distribution** is one CloudFront setup: it says "serve this bucket's
  files at this address".
- The **origin** is where CloudFront fetches the files from — your S3 bucket.
- **Caching** means CloudFront keeps a copy at the edge after the first
  request, and reuses it. If you change a file, you must tell CloudFront to
  fetch the new version — that is called an **invalidation**.
- The **default root object** is the file served when someone opens the
  address with no file name — for a website that is `index.html`.
- CloudFront gives you HTTPS automatically. HTTPS is the lock icon in the
  browser: it means nobody between the visitor and the server can read or
  change the files in transit.

## IAM — the keys

IAM (Identity and Access Management) decides who can do what in your AWS
account.

- The **root user** is the account itself. It can do everything, including
  delete the account. You almost never sign in as root. Turn on **MFA**
  (multi-factor authentication — a code from your phone on top of the
  password) for it, then leave it alone.
- An **IAM user** is a separate login for a person or a job, with only the
  permissions it needs. PushDeploy work happens as an IAM user, never as root.
- A **policy** is a written rule: "this user may upload files to this one
  bucket" or "this function may read that one table". Policies are how you
  say yes and no precisely.
- A **role** is a set of permissions that a service (like Lambda) can wear
  temporarily while it does a job — instead of storing a password anywhere.
- **Least privilege** is the rule behind all of it: every piece gets only
  the access it needs to do its job, and nothing more. The builder can write
  to S3 but cannot delete your account. This is the security habit
  interviewers check for.

## How the three fit together in PushDeploy

S3 holds the finished website files. CloudFront is the only thing allowed to
read them, and it serves them to the world. IAM is the set of keys that lets
each part do its one job — the builder may write to the bucket, the deploy
function may read the deployment table, and nobody may do anything else.

## Words to remember

- **Bucket** — a folder in S3. **Object** — a file in a bucket.
- **CDN / edge location** — copies of your files near your visitors.
- **Origin** — where the CDN fetches the files from (your bucket).
- **Invalidation** — telling the CDN to fetch a fresh copy.
- **MFA** — a phone code on top of a password.
- **Least privilege** — give each piece only the access it needs.
