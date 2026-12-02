# The dashboard: every deployment in one place

Plain words. Every term is explained the first time it appears.

## The big idea first

After a push, the answer to "did it go live?" used to live in three
different places: the GitHub delivery log, the CodeBuild build history,
and the CloudFront address. The dashboard puts the answer in one
place: a page that lists every deployment — which commit, when,
whether it worked, the live site link, and the build logs. One look,
and you know the state of the site.

## DynamoDB — a table, not a server

DynamoDB is AWS's database that you never set up, patch, or back up:
you ask for a table, and AWS runs it. A table holds **items** (rows),
and each item has a **key** that identifies it. This table,
pushdeploy-deployments, holds one item per build, and the key is the
build id — the build's ARN, which is unique, so one build can never
overwrite another by accident.

An item is just named fields: repository, commit, branch, status,
started at, finished at, log URL, site URL. There is no fixed shape
to declare up front — an item can hold whatever fields the code
writes, which is why the record function can add a field later without
changing the table.

Two more things matter. First, **pay-per-request** billing: the table
charges a tiny amount per read and write, and nothing when idle. A
dashboard that records one build a day costs effectively nothing.
Second, the table is the dashboard's memory. The page never asks
CodeBuild "what happened?" — it asks the table, which already knows.

## EventBridge — the postman for events

Every AWS service sends **events** when things happen: a build
starts, a file is uploaded, a function errors. EventBridge is the
service that carries those events to whoever asked for them. You write
a **rule** — "when this kind of event happens, call this target" —
and EventBridge does the delivering.

The dashboard's rule says: when a CodeBuild build state change event
arrives for the pushdeploy-build project, call the record function.
CodeBuild sends one event when the build starts (IN_PROGRESS) and one
when it finishes (SUCCEEDED, FAILED, and so on). The record function
writes the first event's start time and the second event's finish
time into the same record, so one build ends up as one row with both
times.

The rule matches only this one project, so builds from other projects
on the same account never reach the function.

## Why the dashboard reads from a table

There are two ways to show deployments: ask CodeBuild for its build
history every time someone opens the page, or write each build into a
table once and read the table. The dashboard uses the table, for three
reasons:

1. **It is fast.** Reading 20 small records from a table takes
   milliseconds, and it works the same whether there were 5 builds
   or 500.
2. **It is cheap.** A page view costs one table read. Asking
   CodeBuild would cost a build-history call per view, and CodeBuild
   only keeps a limited history anyway.
3. **It survives.** The table is the record. Even if a build log is
   deleted or a project is renamed, the deployment history stays.

The price is a small delay: a deployment appears on the dashboard
when its event arrives, seconds after the build changes state — not
instantly, but close enough that nobody notices.

## The two functions, and why there are two

The dashboard has two Lambda functions because reading and writing
are two different jobs:

- **record** writes. It is called by EventBridge, never by a human,
  and it is the only function allowed to change the table. It checks
  its settings first (table name, site URL) and writes nothing if
  they are missing.
- **api** reads. It is called by the dashboard page through API
  Gateway, and it only reads the table — it cannot change anything.
  It needs no login, because a deployment record holds nothing
  secret: a commit id, a status, two links.

Splitting them keeps the permissions honest: the page can never write
to the table, and the event handler can never be called from a
browser.

## How the pieces fit together now

Push to main. GitHub signs the push details and sends them to the
webhook URL. API Gateway passes the request to the Lambda function.
The function checks the signature, ignores anything that is not a push
to main, and starts a CodeBuild build for that commit. CodeBuild
checks out the commit, builds the site, uploads the finished files to
S3, and tells CloudFront to fetch fresh copies. As the build runs,
CodeBuild sends state change events; EventBridge catches them and
calls the record function, which writes the build into the DynamoDB
table. The dashboard page asks the api function for the latest 20
records and shows them: commit, time, status, live site, build logs.
A minute or two after the push, the new site is live — and the
dashboard proves it.

## Words to remember

- **DynamoDB** — AWS's database: you ask for a table, AWS runs it.
- **Item** — one row in a table; here, one build.
- **Key** — the field that identifies an item; here, the build id.
- **Pay-per-request** — the table charges per read and write, and
  nothing when idle.
- **EventBridge** — the service that carries events between AWS
  services.
- **Rule** — an EventBridge instruction: when this event happens,
  call this target.
- **Event** — a message that something happened, with the details
  inside it.
