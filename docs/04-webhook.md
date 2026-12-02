# The webhook: a GitHub push starts a deploy by itself

Plain words. Every term is explained the first time it appears.

## The big idea first

Pushing code to GitHub is one click. Deploying it is a dozen steps:
download the code, upload the files, clear the cache. A webhook turns
those dozen steps into zero: GitHub notices the push and tells
PushDeploy about it, and PushDeploy does the rest on its own. You push,
and a minute later the new site is live.

## What a webhook is

A webhook is a promise between two services: "when something happens
here, I will call this web address and tell you about it". GitHub keeps
a list of web addresses for each repository. When code is pushed, GitHub
sends a POST request (a web request carrying data) to each address on
the list, with the push details inside: which repository, which branch,
which commit. The address does not have to be a website a human visits
— it only has to be a program that answers.

That is the difference between a webhook and the deploy engine. The
engine is a command you run. The webhook is a doorbell: GitHub rings
it, and the house answers.

## Why the signature matters

Anyone on the internet could send a POST request to that address and
pretend to be GitHub. If the function believed them, an attacker could
make it deploy anything — including a website that is not yours.

So GitHub and the function share a secret: a long random string that
only the two of them know. Before GitHub sends a request, it signs the
request body with the secret (a mathematical stamp called HMAC, made
with the SHA-256 hash function) and puts the stamp in a header called
X-Hub-Signature-256. The function signs the body the same way and
compares the two stamps. Same stamp, same secret, so the request is
genuine. Different stamp, and the function answers 401 (unauthorised)
and does nothing.

Two details make the check safe. First, the comparison uses a function
called compare_digest, which always takes the same amount of time, so
an attacker cannot guess the stamp one character at a time by timing
how long the answer takes. Second, the secret is never written in the
code. It lives in an environment variable on the function, which only
AWS can read.

## API Gateway — the front door

A Lambda function has no web address of its own. API Gateway gives it
one. It is the front door: it takes a web request, checks it is shaped
right, and hands it to the function.

There are two kinds of API Gateway. The older one is called REST, the
newer one HTTP API. PushDeploy uses the HTTP API: it is simpler, cheaper,
and all this door needs to do is pass POST requests to one function.
The route is `POST /webhook` — only that path and that method wake the
function up. Anything else gets no answer.

One more piece: API Gateway is not allowed to call the function until
you say so. setup.py adds a permission that says "this one API may
invoke this one function, and nothing else may".

## Lambda — the worker, again

You already met Lambda in the architecture: a worker that wakes up on
events and sleeps the rest of the time. The webhook receiver is a
second Lambda function, separate from the deploy step that comes later.
It wakes up when API Gateway calls it, runs for a few seconds, and goes
back to sleep. You pay only for the seconds it runs, and a push a day
costs nothing on the Free Tier.

The function's job, in order: check the signature, check the event is
a push to main, download the code, run the deploy engine, report what
happened. Anything else — a ping from GitHub, a push to another branch,
a request with the wrong signature — is answered and ignored, never
deployed.

## The tarball and /tmp

GitHub does not send the code file by file. It sends one compressed
file holding the whole repository at that commit, called a tarball,
from an address like
`https://codeload.github.com/<owner>/<repo>/tarball/<commit>`.
Public repositories need no login to download it.

The function needs somewhere to unpack it. Every Lambda function gets
a scratch folder called /tmp, which exists only while the function runs
and disappears when it ends. The function downloads the tarball there,
unpacks it, and hands the unpacked folder to the deploy engine. Inside
the tarball the files sit in one folder named
`<owner>-<repo>-<commit>`, so the function looks for that one folder
after unpacking.

## Why secrets live in environment variables

An environment variable is a named value attached to a running program
— like a sticky note on the function's desk that only the function can
read. The webhook secret, the bucket name, and the distribution id all
live there, set when the function is created. That keeps secrets out of
the code (which is public on GitHub) and out of the repository history,
where they could never be deleted. If a secret ever leaks, you change
the environment variable and the GitHub webhook secret to match — the
code does not change at all.

## How the pieces fit together

Push to main. GitHub signs the push details and sends them to the
webhook URL. API Gateway passes the request to the Lambda function.
The function checks the signature, ignores anything that is not a push
to main, downloads the commit tarball into /tmp, unpacks it, and runs
the deploy engine on the unpacked folder. The engine uploads the files
to S3 and tells CloudFront to fetch fresh copies. A minute later, the
new site is live — and nobody typed a command.

## Words to remember

- **Webhook** — one service calling a web address when something happens.
- **HMAC signature** — a stamp proving a request came from someone who
  knows the secret.
- **API Gateway** — the front door that gives a function a web address.
- **Tarball** — one compressed file holding a whole repository at a commit.
- **/tmp** — the scratch folder a Lambda function gets while it runs.
- **Environment variable** — a named value attached to a running program;
  where secrets live, never in the code.
