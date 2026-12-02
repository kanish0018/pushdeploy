# Shipping: README, diagram, demo, and release

Plain words. Every term is explained the first time it appears.

## The big idea first

Building something that works is only half the job. Shipping is the
other half: making it so someone else can understand it, try it, and
trust it — without you standing next to them explaining. A project
that works but cannot be understood is a private experiment. A shipped
project is a product. This project ships with four things: a README,
a diagram, a demo, and a release.

## The README — the 30-second answer

The README is the first thing anyone sees, and most people give it
about 30 seconds. So it answers three questions, in order: what does
this do, how do I try it, and how does it work. "Push code to GitHub,
it builds and goes live" is the whole product in one line — if a
reader gets nothing else, they get that. The quickstart command comes
next, because a reader who wants to try it should not have to hunt
for it. The architecture and the concept notes come after, for the
reader who wants to understand it. A README that starts with history
or apologies has already lost the reader.

## The diagram — the whole system at a glance

A diagram is worth the words it replaces. Reading a list of services
— webhook, API Gateway, Lambda, CodeBuild, S3, CloudFront, DynamoDB —
tells you the pieces; a diagram shows you how they connect, which is
the part that is hard to hold in your head. The diagram in this repo
(`docs/architecture.svg`) is drawn from code, not by hand: a small
script (`docs/make-architecture-diagram.py`) builds the SVG, so
anyone can re-run it and get the same picture, and changing the system
means changing the script, not redrawing boxes. One page, three rows:
the push across the top, the build and delivery coming back along the
middle, and the dashboard branch underneath. The side notes carry the
two ideas that do not fit in the flow: previews and rollback, and
your own domain.

## The demo — show, don't tell

A demo is proof the thing works, in a form someone can follow. The
demo video (`docs/demo.mp4`, 20 seconds) walks through the same
diagram the README shows: push, build, live, dashboard — one caption
at a time, no narration needed. It is short on purpose: a demo that
runs long stops being a demo and becomes a lecture. The video is
built with ffmpeg from the diagram itself, so it stays in step with
the diagram — change the picture, re-render, and the demo matches.
And the README also gives the live demo in three steps — change one
line in the demo site, push, watch the live page change — because the
strongest demo of a deploy tool is a real deploy. That live demo
needs the CloudFront distribution to exist first, and the README
says so plainly instead of pretending otherwise.

## The release — a version people can point at

A release is a named moment: version 1.0.0, with notes saying what
is in it. Before a release, the project is just "the latest commit",
which moves every day and means nothing to anyone else. After a
release, someone can say "I installed 1.0.0" and everyone knows
exactly what they have. The notes (`RELEASE_NOTES.md`) list what is
included, the honest prerequisites, and the quickstart — the same
information as the README, but frozen at one version. On GitHub, a
release is a tag (a label stuck on one commit, here `v1.0.0`) plus
those notes. The next version, when it comes, gets a new tag and new
notes, and 1.0.0 stays exactly as it was.

## What "shipped" does not mean

Shipping does not mean finished forever. It means this version is
ready to be used and judged. The live wiring — the CloudFront
distribution, the setup scripts run against the real account, the
first real push going live end to end — is still waiting on the
account verification, and the release notes say so. A shipped
project is honest about what is ready and what is not; a project
that hides its unfinished parts is not shipped, it is dressed up.

## Words to remember

- **Shipping** — making a project understandable, tryable, and
  trustworthy to someone who was not there while it was built.
- **README** — the front page of a project: what it does, how to
  try it, how it works.
- **Diagram** — the whole system on one page, showing how the
  pieces connect.
- **Demo** — a short, followable proof that the thing works.
- **Release** — a named version (here 1.0.0) with notes, frozen so
  people can point at it.
- **Tag** — a label stuck on one commit, naming a version.
