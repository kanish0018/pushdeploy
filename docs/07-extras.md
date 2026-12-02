# The extras: previews, rollback, and your own domain

Plain words. Every term is explained the first time it appears.

## The big idea first

The core flow — push, build, deploy, dashboard — answers "is the
site live?" The extras answer the next three questions: "what did
that push look like?", "can I go back to the last good version?",
and "can the site live at my own address?" All three are built on
one idea: every build saves a snapshot of its finished files, and
that snapshot does double duty as the preview and the rollback
source. The custom domain is separate — it is about the address,
not the files.

## Preview deployments

A preview is the site as it looked at one push: the finished files
from that push, served from a folder of their own. Every build
writes its files twice — once to the bucket root, where the live
site lives, and once to `previews/<short commit id>/`, where that
push's copy lives. The preview link is just the site URL plus that
folder: `https://<site>/previews/abc1234/`.

Why it matters: after three more pushes, the live site has moved
on, but the preview of an old push is still there, unchanged. You
can open it and check exactly what that version looked like — which
is what you want when someone reports "it broke after Tuesday's
push" and you need to see Tuesday's site, not today's.

The snapshot costs almost nothing: the files already exist, and
storing a second copy of a small static site is pennies.

## Rollback — going back to a push that worked

Rollback is the undo button. It copies one push's snapshot back to
the bucket root, so the live site becomes that push's files again.
Then it tells CloudFront to fetch fresh copies, so visitors see the
old version within a minute or two.

Two details make it safe. First, the copy uses `--delete`
behaviour: live files that are not in the snapshot are removed.
Without that, a page deleted since that push would survive the
rollback and linger on the live site like a ghost. Second, the
snapshot folders themselves are never touched — a rollback never
deletes the very thing it restores from, and never deletes other
pushes' snapshots.

Rollback only works for pushes that went through a build, because
only a build writes a snapshot. A manual deploy writes no snapshot,
so there is nothing to roll back to — you would deploy the old
folder again by hand instead. That is a fair trade: the automatic
path keeps history, the manual path does not.

## Custom domains — your own address

A CloudFront distribution comes with its own address, something
like `https://d123.cloudfront.net`. It works, but it is not yours:
you cannot put it on a business card. A custom domain — like
`example.com` — is an address you own, pointed at the same site.

Three pieces make it work:

1. **DNS** — the phone book of the internet. It turns a name like
   `example.com` into an address a browser can reach. Route 53 is
   AWS's DNS service: it holds your domain's records in a folder
   called a **hosted zone**.
2. **A certificate** — the thing that makes the padlock appear.
   Without it, browsers warn visitors that the site is not secure.
   ACM (AWS Certificate Manager) issues certificates for free, but
   only after you prove you own the domain: ACM gives you a DNS
   record to put in your hosted zone, and once it sees the record,
   it issues the certificate. This is called **DNS validation**.
3. **An alias record** — the record that points your domain at the
   distribution. It is Route 53's way of pointing a name at an AWS
   service: it costs nothing, and it follows the distribution if
   its address ever changes. It points at the distribution's own
   domain name, not at an IP address.

One surprise: CloudFront only accepts certificates from us-east-1
(N. Virginia), no matter where the rest of the site lives. So the
certificate is requested there, while everything else uses the
normal region. That is an AWS rule, not a choice — the setup script
just follows it.

## Propagation — why a new domain takes minutes

When you change a DNS record, it does not reach every visitor at
once. DNS answers are cached — remembered — by servers around the
world, each for a while. Until those memories expire, some visitors
still get the old answer. This delay is called **propagation**, and
it is why a new domain can take a few minutes (sometimes longer)
before the site loads at it. Nothing is broken; the internet is
just catching up. The validation record uses a short cache time so
ACM sees it quickly, but the alias record still needs its minutes.

## How the pieces fit together now

Push to main. The webhook starts a build. CodeBuild builds the
site and writes it twice: to the bucket root (the live site) and
to `previews/<short commit>/` (the snapshot). CloudFront serves
the live site, and the snapshot is the preview link for that push
— the dashboard shows it on the deployment's row. If a push
breaks the site, rollback copies an earlier snapshot back to the
root and clears the cache. And if the site has a custom domain,
that domain points at the same distribution, so visitors reach the
same site at an address you own. The whole flow is still one push
and nobody typing a command — the extras just give that push a
history, an undo button, and a proper address.

## Words to remember

- **Preview** — the site as it looked at one push, served from its
  snapshot folder.
- **Snapshot** — a copy of one push's finished files, kept under
  `previews/<short commit>/`.
- **Rollback** — copying an earlier snapshot back to the live site.
- **DNS** — the phone book that turns a domain name into an address.
- **Hosted zone** — Route 53's folder for one domain's DNS records.
- **Certificate** — what makes the padlock appear; issued by ACM
  after DNS validation.
- **DNS validation** — proving you own a domain by putting ACM's
  record in your DNS.
- **Alias record** — a DNS record that points a name at an AWS
  service, like a CloudFront distribution.
- **Propagation** — the minutes it takes a DNS change to reach
  every visitor.
