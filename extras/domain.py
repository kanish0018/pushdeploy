#!/usr/bin/env python3
"""Point a domain you own at your PushDeploy site.

One script wires a custom domain up to the CloudFront distribution:

    python extras/domain.py --domain example.com \\
        --distribution-id E1234567890ABC

What it does, in order:
  1. Requests an SSL certificate for the domain from ACM (or reuses
     one that already exists for it).
  2. Creates the DNS records that prove you own the domain, in
     Route 53 (creating the hosted zone first, if there is not one).
  3. Waits for the certificate to be issued.
  4. Updates the CloudFront distribution to serve the domain with
     that certificate.
  5. Creates the alias record that points the domain at the
     distribution.

You need a domain you already own — this script cannot invent one,
and it cannot buy one. It also needs the CloudFront distribution to
exist first: run it after the distribution is created.

One thing that surprises everyone: CloudFront only accepts
certificates from us-east-1 (N. Virginia), no matter where the rest
of the site lives. So the certificate part of this script always
talks to us-east-1, while the rest uses the normal region.
"""

import argparse
import sys
import time
import uuid

import boto3
from botocore.exceptions import ClientError

# The AWS region everything lives in. ap-south-1 is Mumbai, closest to India.
DEFAULT_REGION = "ap-south-1"

# CloudFront only accepts certificates from us-east-1, so the ACM
# client always talks to us-east-1. Route 53 and CloudFront are
# global services, so they take no region at all.
CERT_REGION = "us-east-1"

# The hosted zone id CloudFront itself lives in. An alias record
# points at a distribution through this id — it is the same for every
# CloudFront distribution, and it is not your account id.
CLOUDFRONT_HOSTED_ZONE_ID = "Z2FDTNDATAQYW2"

# How many times to ask ACM for the validation record before giving up.
VALIDATION_ATTEMPTS = 10
VALIDATION_DELAY_SECONDS = 5


def print_plan(args):
    """Print the whole plan. Called by --dry-run; makes zero AWS calls."""
    print(f"[dry run] Would request an ACM certificate for {args.domain}")
    print(f"[dry run]   In {CERT_REGION} (CloudFront only accepts certificates from there).")
    print("[dry run]   Reusing it if one already exists for the domain.")
    print("[dry run] Would create the DNS validation records in Route 53")
    if args.hosted_zone_id:
        print(f"[dry run]   In hosted zone {args.hosted_zone_id}.")
    else:
        print(f"[dry run]   Creating the hosted zone for {args.domain} first, if needed.")
    print("[dry run] Would wait for the certificate to be issued.")
    print(f"[dry run] Would update CloudFront distribution {args.distribution_id}")
    print(f"[dry run]   To serve {args.domain} with the new certificate.")
    print(f"[dry run] Would create the alias A record for {args.domain}")
    print("[dry run]   Pointing at the distribution.")
    print("[dry run] Nothing was sent to AWS.")


def find_certificate(acm, domain):
    """The ARN of a certificate already issued for this domain, or None.

    Checking first is what makes the script safe to re-run: a second
    run reuses the certificate instead of requesting a duplicate.
    """
    paginator = acm.get_paginator("list_certificates")
    for page in paginator.paginate(CertificateStatuses=["PENDING_VALIDATION", "ISSUED"]):
        for cert in page.get("CertificateSummaryList", []):
            if cert.get("DomainName") == domain:
                return cert.get("CertificateArn")
    return None


def get_validation_record(acm, cert_arn):
    """The DNS record that proves you own the domain.

    ACM answers a certificate request with a record to put in your
    DNS: a name, a type (CNAME) and a value. The record sometimes
    takes a moment to appear, so this asks a few times before giving
    up. Returns (name, type, value).
    """
    for attempt in range(VALIDATION_ATTEMPTS):
        certificate = acm.describe_certificate(CertificateArn=cert_arn)["Certificate"]
        options = certificate.get("DomainValidationOptions", [])
        for option in options:
            record = option.get("ResourceRecord")
            if record:
                return record["Name"], record["Type"], record["Value"]
        if attempt < VALIDATION_ATTEMPTS - 1:
            time.sleep(VALIDATION_DELAY_SECONDS)
    raise ValueError(
        f"ACM did not return a validation record for {cert_arn} "
        f"after {VALIDATION_ATTEMPTS} tries."
    )


def get_or_create_hosted_zone(route53, domain, hosted_zone_id=None):
    """The hosted zone id for the domain: the given one, an existing
    one, or a newly created one. A hosted zone is Route 53's folder
    for one domain's DNS records."""
    if hosted_zone_id:
        return hosted_zone_id
    response = route53.list_hosted_zones_by_name(DNSName=domain, MaxItems="1")
    for zone in response.get("HostedZones", []):
        # Zone names end with a dot: "example.com." — strip it to compare.
        if zone.get("Name", "").rstrip(".") == domain:
            return zone["Id"]
    zone = route53.create_hosted_zone(
        Name=domain,
        CallerReference=str(uuid.uuid4()),
    )
    print(f"Created hosted zone for {domain}: {zone['HostedZone']['Id']}")
    return zone["HostedZone"]["Id"]


def upsert_record(route53, zone_id, record_set):
    """Write one DNS record (or overwrite it if it is already there).
    UPSERT means "create or replace" — running the script twice
    writes the same record twice, which is harmless."""
    route53.change_resource_record_sets(
        HostedZoneId=zone_id,
        ChangeBatch={
            "Changes": [
                {"Action": "UPSERT", "ResourceRecordSet": record_set}
            ]
        },
    )


def update_distribution(cloudfront, distribution_id, domain, cert_arn):
    """Tell the distribution to serve the domain with the certificate.
    Returns the distribution's own domain name, for the alias record.
    """
    response = cloudfront.get_distribution(Id=distribution_id)
    distribution = response["Distribution"]
    config = distribution["DistributionConfig"]
    # Aliases are the extra domain names a distribution answers to.
    config["Aliases"] = {"Quantity": 1, "Items": [domain]}
    # sni-only means the certificate is served by name, which is
    # free; the dedicated-IP option costs money and is not needed.
    config["ViewerCertificate"] = {
        "ACMCertificateArn": cert_arn,
        "SSLSupportMethod": "sni-only",
        "MinimumProtocolVersion": "TLSv1.2_2021",
        "Certificate": cert_arn,
        "CertificateSource": "acm",
    }
    cloudfront.update_distribution(
        DistributionConfig=config,
        Id=distribution_id,
        IfMatch=response["ETag"],
    )
    print(f"Updated distribution {distribution_id} to serve {domain}.")
    return distribution["DomainName"]


def main(argv=None):
    """Read the command line and wire the domain up."""
    parser = argparse.ArgumentParser(
        description="Point a domain you own at the CloudFront distribution."
    )
    parser.add_argument(
        "--domain",
        required=True,
        help="domain you own, e.g. example.com",
    )
    parser.add_argument(
        "--distribution-id",
        required=True,
        help="CloudFront distribution id, e.g. E1234567890ABC",
    )
    parser.add_argument(
        "--hosted-zone-id",
        default=None,
        help="Route 53 hosted zone id for the domain. "
        "If not given, the existing zone is reused, or one is created.",
    )
    parser.add_argument(
        "--region",
        default=DEFAULT_REGION,
        help=f"AWS region (default {DEFAULT_REGION}). "
        "The certificate is always requested in us-east-1.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would happen without touching AWS at all",
    )
    args = parser.parse_args(argv)

    if args.dry_run:
        print_plan(args)
        return 0

    # The certificate client always talks to us-east-1: CloudFront
    # only accepts certificates from there.
    acm = boto3.client("acm", region_name=CERT_REGION)
    route53 = boto3.client("route53")
    cloudfront = boto3.client("cloudfront")

    # 1. Certificate: reuse one for this domain, or request a new one.
    cert_arn = find_certificate(acm, args.domain)
    if cert_arn:
        print(f"Reusing certificate for {args.domain}: {cert_arn}")
    else:
        cert_arn = acm.request_certificate(
            DomainName=args.domain,
            ValidationMethod="DNS",
        )["CertificateArn"]
        print(f"Requested certificate for {args.domain}: {cert_arn}")

    # 2. Prove you own the domain: put ACM's validation record in DNS.
    zone_id = get_or_create_hosted_zone(route53, args.domain, args.hosted_zone_id)
    name, record_type, value = get_validation_record(acm, cert_arn)
    upsert_record(
        route53,
        zone_id,
        {
            "Name": name,
            "Type": record_type,
            "TTL": 60,
            "ResourceRecords": [{"Value": value}],
        },
    )
    print(f"Created validation record {name} in zone {zone_id}.")

    # 3. Wait until the certificate is issued. ACM checks the DNS
    # record on its own; this just waits for the answer.
    print("Waiting for the certificate to be issued...")
    acm.get_waiter("certificate_validated").wait(CertificateArn=cert_arn)
    print("Certificate issued.")

    # 4. Serve the domain from the distribution, with the certificate.
    dist_domain = update_distribution(
        cloudfront, args.distribution_id, args.domain, cert_arn
    )

    # 5. Point the domain at the distribution with an alias record.
    # An alias record is Route 53's way of pointing a name at an AWS
    # service: it costs nothing and follows the distribution if its
    # address ever changes. The value is the distribution's own
    # domain name, not an IP address.
    upsert_record(
        route53,
        zone_id,
        {
            "Name": args.domain,
            "Type": "A",
            "AliasTarget": {
                "HostedZoneId": CLOUDFRONT_HOSTED_ZONE_ID,
                "DNSName": dist_domain,
                "EvaluateTargetHealth": False,
            },
        },
    )
    print(f"Created alias record for {args.domain}.")

    print()
    print("Domain ready")
    print(f"  Domain: https://{args.domain}")
    print("  DNS changes can take a few minutes to reach every visitor")
    print("  (this is called propagation) — if the site does not load")
    print("  right away, wait and try again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
