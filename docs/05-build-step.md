# The build step: pushed code is built, then deployed

Plain words. Every term is explained the first time it appears.

## The big idea first

The code you push is not always the website visitors see. Sometimes it
is: a folder of HTML and CSS files is already a website. But often the
pushed code is raw material — source files, a framework, a list of
dependencies — and the real website has to be made from it first. That
making is the **build**. PushDeploy builds the pushed code, then
deploys the result, so what visitors see is always the finished site,
never the raw material.

## Why build at all

A modern website is usually written with tools that a browser cannot
run directly. The code says things like "import this library" or "use
this component", and the browser understands neither. The build step
does two jobs:

1. **Install** — download the libraries the site lists in its
   `package.json` (the file that names the project and its
   dependencies). This is `npm install`, and the list of libraries
   comes from the **registry**, npm's public warehouse of code.
   `npm ci` does the same job but installs exactly the versions a
   `package-lock.json` lists, so the build is the same every time.
2. **Build** — run the project's build script (`npm run build`). The
   script turns the source files into plain HTML, CSS and JavaScript
   a browser can read, and writes them into a folder called `dist/`
   (short for "distribution" — the finished product, ready to hand
   out).

When there is no `package.json`, there is nothing to install and
nothing to build: the site is already plain files, and the build step
just copies them. The demo site works this way.

## CodeBuild — a clean room per build

CodeBuild is the AWS service that runs builds. Each build starts from
a clean copy of a standard image — a Linux container with node, npm
and the AWS CLI already installed — runs the build instructions, and
then throws the container away. A build can never pollute the next
one, because nothing survives between builds except the files the
build itself uploaded.

You pay only for the minutes a build runs, and a push a day costs
nothing on the Free Tier. A build that takes two minutes costs two
minutes, whether it runs once a day or a hundred times.

## The buildspec — the recipe

The build instructions live in a file called `buildspec.yml`. It is a
recipe in three phases, and CodeBuild runs them in order:

- **install** — get the tools ready. The standard image already has
  node and npm, so this phase just proves they are there.
- **build** — make the finished site. If the site folder has a
  `package.json`, run `npm ci` and `npm run build`; if it does not,
  do nothing.
- **post_build** — after the build, put the result live. Work out
  which folder holds the finished site (`dist/` when the site was
  built, the site folder itself when it was not), sync it to the S3
  bucket, and tell CloudFront to fetch fresh copies.

The buildspec reads its settings — which bucket, which distribution,
which folder — from environment variables on the CodeBuild project,
so the same recipe works for any site.

## Building is not deploying

Building and deploying are two halves of one job, and it helps to keep
them separate in your head:

- **Building** makes the finished files. It answers "what is the
  website?" — install the libraries, run the build script, get the
  `dist/` folder.
- **Deploying** puts those files where visitors can reach them. It
  answers "where does the website live?" — upload to S3, clear the
  CloudFront cache.

The deploy engine from the earlier note is the second half on its own:
one command that uploads a folder and invalidates the cache, run by a
person. The buildspec's post_build does the same two steps, but inside
a build, run by CodeBuild. Same job, different caller — which is why
both exist and neither replaces the other.

## How the pieces fit together now

Push to main. GitHub signs the push details and sends them to the
webhook URL. API Gateway passes the request to the Lambda function.
The function checks the signature, ignores anything that is not a push
to main, and starts a CodeBuild build for that commit. CodeBuild
checks out the commit, builds the site, uploads the finished files to
S3, and tells CloudFront to fetch fresh copies. A minute or two later,
the new site is live — and nobody typed a command.

The webhook no longer downloads the code itself or deploys anything.
Its job is smaller now: check the push is genuine, start the build,
report the build id. The build does the heavy work, and the deploy
engine stays as the manual path for when a person wants to deploy a
folder by hand.

## Words to remember

- **Build** — turning pushed source code into the finished website.
- **package.json** — the file that names a project and lists its
  dependencies.
- **npm ci** — install exactly the dependency versions a lock file
  lists, so the build is the same every time.
- **dist/** — the folder a build script writes the finished site into.
- **CodeBuild** — the AWS service that runs builds in a clean room.
- **buildspec** — the recipe a build follows, in install, build and
  post_build phases.
- **Deploy** — putting the finished files where visitors can reach
  them; the second half of the job, after building.
