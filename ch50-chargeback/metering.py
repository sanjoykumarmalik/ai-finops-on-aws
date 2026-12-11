#!/usr/bin/env python3
"""Lab 50.1: bill per outcome through AWS Marketplace. Each hour, report every tenant's invoices posted
correctly within SLA (from the outcomes table) with BatchMeterUsage, dimension 'invoices_posted'.

New SaaS integrations identify the buyer by CustomerAWSAccountId and LicenseArn (Concurrent Agreements,
from 2026-06-01), not CustomerIdentifier and ProductCode. Up to 25 records a call; records 24 hours or more
after the event are rejected, and a month's records close at 06:00 UTC on the 1st. Identical requests are
idempotent, so a retry of the same hour cannot double-bill; UnprocessedRecords are retried.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
DIMENSION = "invoices_posted"


def records(hour, counts, licenses):
    """counts: {tenant: invoices posted in the hour}; licenses: {tenant: (buyer account id, license ARN)}."""
    out = []
    for tenant, n in sorted(counts.items()):
        if n <= 0 or tenant not in licenses:          # direct-contract tenants are invoiced, not metered
            continue
        acct, lic = licenses[tenant]
        out.append({"Timestamp": hour, "CustomerAWSAccountId": acct, "LicenseArn": lic,
                    "Dimension": DIMENSION, "Quantity": int(n)})
    return out


def meter(mm, recs, max_retries=3):
    """Send in batches of 25; retry unprocessed records. Returns {status: count}."""
    status, pending, tries = {}, list(recs), 0
    while pending and tries <= max_retries:
        retry = []
        for i in range(0, len(pending), 25):
            r = mm.batch_meter_usage(UsageRecords=pending[i:i + 25])
            for res in r.get("Results", []):
                status[res["Status"]] = status.get(res["Status"], 0) + 1
            retry += r.get("UnprocessedRecords", [])
        pending, tries = retry, tries + 1
    if pending:
        status["unprocessed"] = len(pending)
    return status
