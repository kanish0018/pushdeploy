"""Tests for the custom-domain setup script.

boto3 is mocked throughout, so no test touches real AWS. The tests
check the script's decisions: the certificate is requested in
us-east-1, the validation record and the alias record are created,
the distribution is updated with the domain and the certificate, and
a dry run makes zero AWS calls.
"""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# domain.py lives one folder up from this file.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import domain  # noqa: E402

CERT_ARN = "arn:aws:acm:us-east-1:123:certificate/abc-123"
ZONE_ID = "Z999"
DIST_DOMAIN = "d123.cloudfront.net"
ARGS = ["--domain", "example.com", "--distribution-id", "E123"]


def _mock_clients(existing_cert=False, existing_zone=False):
    acm = mock.MagicMock()
    if existing_cert:
        acm.get_paginator.return_value.paginate.return_value = [
            {
                "CertificateSummaryList": [
                    {"DomainName": "example.com", "CertificateArn": CERT_ARN}
                ]
            }
        ]
    else:
        acm.get_paginator.return_value.paginate.return_value = [
            {"CertificateSummaryList": []}
        ]
    acm.request_certificate.return_value = {"CertificateArn": CERT_ARN}
    acm.describe_certificate.return_value = {
        "Certificate": {
            "DomainValidationOptions": [
                {
                    "ResourceRecord": {
                        "Name": "_abc.example.com.",
                        "Type": "CNAME",
                        "Value": "_xyz.acm-validations.aws.",
                    }
                }
            ]
        }
    }
    waiter = mock.MagicMock()
    acm.get_waiter.return_value = waiter

    route53 = mock.MagicMock()
    if existing_zone:
        route53.list_hosted_zones_by_name.return_value = {
            "HostedZones": [{"Id": ZONE_ID, "Name": "example.com."}]
        }
    else:
        route53.list_hosted_zones_by_name.return_value = {"HostedZones": []}
    route53.create_hosted_zone.return_value = {
        "HostedZone": {"Id": ZONE_ID, "Name": "example.com."}
    }

    cloudfront = mock.MagicMock()
    cloudfront.get_distribution.return_value = {
        "Distribution": {
            "DomainName": DIST_DOMAIN,
            "DistributionConfig": {
                "Aliases": {"Quantity": 0, "Items": []},
                "ViewerCertificate": {
                    "CloudFrontDefaultCertificate": True,
                },
            },
        },
        "ETag": "ETAG1",
    }
    return acm, route53, cloudfront, waiter


class DomainTests(unittest.TestCase):
    def _patch_boto(self, acm, route53, cloudfront):
        """Make boto3.client return our mocks, remembering the region
        each client was created with."""
        created = {}

        def fake_client(service, **kwargs):
            created[service] = kwargs.get("region_name")
            return {
                "acm": acm,
                "route53": route53,
                "cloudfront": cloudfront,
            }[service]

        patcher = mock.patch.object(domain.boto3, "client", side_effect=fake_client)
        return patcher, created

    def test_dry_run_makes_zero_aws_calls(self):
        with mock.patch.object(domain.boto3, "client") as mock_client:
            output = io.StringIO()
            with redirect_stdout(output):
                result = domain.main(ARGS + ["--dry-run"])
            mock_client.assert_not_called()
        self.assertEqual(result, 0)
        text = output.getvalue()
        self.assertIn("us-east-1", text)
        self.assertIn("example.com", text)
        self.assertIn("Nothing was sent to AWS.", text)

    def test_certificate_requested_in_us_east_1(self):
        acm, route53, cloudfront, _ = _mock_clients()
        patcher, created = self._patch_boto(acm, route53, cloudfront)
        with patcher:
            domain.main(ARGS)
        # CloudFront only accepts certificates from us-east-1, so the
        # ACM client must be created there — never in the normal region.
        self.assertEqual(created["acm"], "us-east-1")

    def test_full_run_wires_the_domain(self):
        acm, route53, cloudfront, waiter = _mock_clients()
        patcher, _ = self._patch_boto(acm, route53, cloudfront)
        with patcher:
            result = domain.main(ARGS)
        self.assertEqual(result, 0)

        # A new certificate was requested, with DNS validation.
        acm.request_certificate.assert_called_once_with(
            DomainName="example.com", ValidationMethod="DNS"
        )
        # The script waited for the certificate to be issued.
        acm.get_waiter.assert_called_once_with("certificate_validated")
        waiter.wait.assert_called_once_with(CertificateArn=CERT_ARN)

        # Two DNS records were written: the validation record, then
        # the alias record pointing the domain at the distribution.
        self.assertEqual(route53.change_resource_record_sets.call_count, 2)
        first = route53.change_resource_record_sets.call_args_list[0]
        first_record = first.kwargs["ChangeBatch"]["Changes"][0]["ResourceRecordSet"]
        self.assertEqual(first_record["Name"], "_abc.example.com.")
        self.assertEqual(first_record["Type"], "CNAME")
        second = route53.change_resource_record_sets.call_args_list[1]
        second_record = second.kwargs["ChangeBatch"]["Changes"][0]["ResourceRecordSet"]
        self.assertEqual(second_record["Name"], "example.com")
        self.assertEqual(second_record["Type"], "A")
        alias = second_record["AliasTarget"]
        self.assertEqual(alias["HostedZoneId"], "Z2FDTNDATAQYW2")
        self.assertEqual(alias["DNSName"], DIST_DOMAIN)

        # The distribution now serves the domain with the certificate.
        cloudfront.update_distribution.assert_called_once()
        _, kwargs = cloudfront.update_distribution.call_args
        self.assertEqual(kwargs["Id"], "E123")
        self.assertEqual(kwargs["IfMatch"], "ETAG1")
        config = kwargs["DistributionConfig"]
        self.assertEqual(config["Aliases"]["Items"], ["example.com"])
        self.assertEqual(
            config["ViewerCertificate"]["ACMCertificateArn"], CERT_ARN
        )

    def test_existing_certificate_is_reused(self):
        acm, route53, cloudfront, _ = _mock_clients(existing_cert=True)
        patcher, _ = self._patch_boto(acm, route53, cloudfront)
        with patcher:
            domain.main(ARGS)
        acm.request_certificate.assert_not_called()
        # The rest of the flow still runs with the reused certificate.
        cloudfront.update_distribution.assert_called_once()
        config = cloudfront.update_distribution.call_args.kwargs["DistributionConfig"]
        self.assertEqual(
            config["ViewerCertificate"]["ACMCertificateArn"], CERT_ARN
        )

    def test_existing_hosted_zone_is_reused(self):
        acm, route53, cloudfront, _ = _mock_clients(existing_zone=True)
        patcher, _ = self._patch_boto(acm, route53, cloudfront)
        with patcher:
            domain.main(ARGS)
        route53.create_hosted_zone.assert_not_called()
        # The records were written into the existing zone.
        for call in route53.change_resource_record_sets.call_args_list:
            self.assertEqual(call.kwargs["HostedZoneId"], ZONE_ID)


if __name__ == "__main__":
    unittest.main()
