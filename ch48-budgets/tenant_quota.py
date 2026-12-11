#!/usr/bin/env python3
"""Per-tenant daily token quota in CompanyASaaSProd's gateway (Chapter 48).

Each tenant has contracted daily tokens (from its plan and volume). Over quota x contracted:
  Standard plan   new extraction requests go to the batch queue (Chapter 28): no error, no SLA breach inside
                  4 business hours, and half the token price
  Enterprise      the request goes through and the account team gets an alert: CompanyB's 30-minute SLA makes a
                  deferral cost more than the spend it saves (spend_limits.tenant_quota_value)
The counter resets at 00:00 UTC, the same moment the AI cost budgets reset.
Status: [TESTED-OFFLINE].
"""
import datetime as dt


class TenantQuota:
    def __init__(self, contracted, plans, quota=1.5, alert=1.2):
        self.contracted, self.plans = dict(contracted), dict(plans)
        self.quota, self.alert = quota, alert
        self.day, self.used, self.alerted = None, {}, set()

    def _roll(self, now):
        d = now.astimezone(dt.timezone.utc).date()
        if d != self.day:
            self.day, self.used, self.alerted = d, {}, set()

    def admit(self, tenant, tokens, now):
        """Returns (decision, alert): decision is 'invoke' or 'defer'; alert is None or a message, sent once a day."""
        self._roll(now)
        used = self.used.get(tenant, 0) + tokens
        limit = self.contracted[tenant]
        alert = None
        if used > self.alert * limit and tenant not in self.alerted:
            self.alerted.add(tenant)
            alert = f"{tenant}: {used / limit:.0%} of contracted daily tokens"
        if used > self.quota * limit and self.plans[tenant] == "standard":
            return "defer", alert            # not counted: the batch job is metered when it runs
        self.used[tenant] = used
        return "invoke", alert
