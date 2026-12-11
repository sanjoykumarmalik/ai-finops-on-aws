# Chapter 29. Cross-Region Inference and Region Economics

> **Field decision.** In-Region, geographic, or global routing for each tenant?

## 29.1 Three scopes, two prices

Amazon Bedrock can serve a request in three scopes:

- **In-Region.** You call a foundation model ID in one Region, and the request is processed there. Not every model offers it. Claude Haiku 4.5 on demand is reached through an inference profile. Nova Lite can still be called in-Region.
- **Geographic cross-Region inference.** You call a profile such as `us.anthropic.claude-haiku-4-5-20251001-v1:0`. Bedrock may process the request in any Region the profile lists, all within one geography. In the 2026-12-10 Price List, these calls bill at the source Region's regional rate. There is no separate "geographic" price row.
- **Global cross-Region inference.** You call a `global.` profile, and the request may be processed in any supported commercial Region. Global requests bill at the source Region's global rate. For Claude Haiku 4.5 in us-east-1, that is USD 1.00 and USD 5.00 per million input and output tokens, against USD 1.10 and USD 5.50 regional, so global is 1 ÷ 1.1 of the price, about 9 percent lower [MEASURED].

So the economic question is narrow: is a 9 percent discount on one tenant's token bill worth the contract and control work needed to allow processing anywhere? The capacity question is broader. Cross-Region profiles exist to give you throughput your source Region alone cannot. [Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md) assumed that every CompanyASaaSProd tenant requires US processing. This chapter tests that assumption.

## 29.2 What changes when a request may leave the Region

- **Residency.** A geographic profile keeps processing inside its geography, which is the US for `us.` profiles. A global profile does not. Contracts, data processing agreements and sector rules decide which scopes a tenant permits. Engineering does not.
- **Authorization.** To call a geographic profile, IAM must allow the profile and the foundation model in every destination Region the profile lists. A global profile's foundation-model ARN has no Region (`arn:aws:bedrock:::foundation-model/...`), and its requests carry `aws:RequestedRegion` = `unspecified`. A Region allow-list SCP that checks `aws:RequestedRegion` therefore blocks global calls. That may be what you want, but make it a decision, not an accident.
- **Quota.** Quotas for cross-Region profiles are managed in the source Region. Output tokens burn down quota at the model's rate: 5x for Claude Haiku 4.5 ([Chapter 26](26-prompt-and-output-token-budgets.md)).
- **Caching.** Cache entries live on the server that wrote them. The User Guide warns that cross-Region inference "may lead to increased cache writes" at times of high demand ([Chapter 27](27-prompt-caching.md)). That warning is the hidden cost in this chapter's example.

## 29.3 Check that each profile bills at the rate you assume

[Chapter 6](06-pricing-data-you-can-reproduce.md) mapped the `us.` geographic profile to the Price List's Regional rows and the `global.` profile to its Global rows, and promised to check that mapping against the bill. CUR 2.0 records both halves. The profile is in `line_item_resource_id`, and the rate is in the usage type (`..._Global-Units` for global). Query 29.2 ([`sql/29-02-profile-price-mapping.sql`](../ch29-cross-region/sql/29-02-profile-price-mapping.sql)) groups token spend by the two. It flags any geographic-profile line billed at a global rate, and any global-profile line billed at a regional rate.

On CompanyASaaSProd's simulated bill every `us.` line bills at the regional rate, which is what the Price List implies: there is no separate geographic row for Claude Haiku 4.5. Lines from CompanyB's application inference profile ([Chapter 10](10-attributing-bedrock-usage.md)) appear as `application-profile`. They take the scope of the profile they were copied from. Run the query on your first month of real traffic. Treat any `unexpected = 1` row as a pricing question for your account team, not a rounding difference.

## 29.4 Worked example: should Starter tenants allow global processing?

CompanyASaaSProd's contracts ([`residency.yaml`](../ch29-cross-region/residency.yaml), [ILLUSTRATIVE]):

- **CompanyB:** US processing only, by MSA clause.
- **CompanyC:** US processing only, by its business associate agreement (BAA).
- **CompanyD and the long tail:** the standard DPA v3, which names "AWS US Regions".

Product proposes a DPA v4 that permits global processing for Starter-plan tenants. [`region_planner.py`](../ch29-cross-region/region_planner.py) prices every tenant both ways. It uses [Chapter 26](26-prompt-and-output-token-budgets.md)'s token profile and [Chapter 27](27-prompt-caching.md)'s tenant-context caching, because the cache's hit rate depends on where requests land.

**Formula 29.1:** saving of global = attempts × (geographic attempt cost − global attempt cost)

**Formula 29.2:** net saving = Formula 29.1 − extra cache-write cost if global routing lowers the tenant's cache affinity

```bash
python3 ch29-cross-region/region_planner.py
```

```
tenant        geographic    global   saving   saving if global cache affinity 0.7  allowed now -> proposed
t-companyb         6,018     5,471      547                                  -325  geographic -> geographic
t-companyc         2,509     2,281      228                                  -135  geographic -> geographic
t-companyd           513       466       47                                   -24  geographic -> geographic/global
t-longtail         3,692     3,357      336                                  -144  geographic -> geographic/global

DPA v4 for t-companyd, t-longtail: $382/month at equal cache affinity; -$168/month if global routing cuts affinity to 0.7
```

Monthly USD. Prices are [MEASURED]. Contract terms, volumes and the 0.7 affinity are [ILLUSTRATIVE].

Reading it:

- **The prize is small.** At equal cache behavior, DPA v4 saves USD 382 a month. Rolling out a new DPA to 413 tenants costs more than that in legal and customer-success time in the first year.
- **The prize can be negative.** The cached tenant context (6,200 tokens) is larger than the uncached document, so the cache dominates the input bill. If spreading requests over more Regions lowers cache affinity from 0.9 to 0.7, the extra writes cost more than the 9 percent discount saves. The same arithmetic applies to CompanyB, who could never use global anyway.
- **So measure before you move.** The test is cheap and reversible. Route one Starter tenant whose DPA already permits it through the global profile for two weeks. Compare its Query 27.1 hit share with its geographic baseline, then rerun the planner with the measured affinity.

CompanyASaaSProd's decision is to keep all tenants geographic and not issue DPA v4 for cost reasons. The global profile stays available for one purpose: as a *capacity* reserve for Starter traffic during a regional event, if a future DPA permits it. That is a reliability and compliance decision, which [Chapter 52](52-security-and-compliance-costs.md) weighs with the other compliance costs.

## 29.5 Controls: make the residency rule enforceable

A residency promise that rests on application code alone is one bad deploy away from an incident. CompanyASaaSProd enforces it at three layers:

1. **Identity policy on the restricted roles.** Attach [`iam-deny-global-for-restricted-roles.json`](../ch29-cross-region/iam-deny-global-for-restricted-roles.json) to the extraction roles for the Enterprise and Growth plans (`companyasaasprod-extraction-enterprise`, `companyasaasprod-extraction-growth`). It denies `InvokeModel` on any `global.` inference profile and on Region-less foundation-model ARNs. Even a misconfigured client cannot reach global from those roles.
2. **SCP for accounts that must never use global.** [`scp-deny-global-inference.json`](../ch29-cross-region/scp-deny-global-inference.json) denies Bedrock actions when `aws:RequestedRegion` is `unspecified` and the inference profile ARN matches `global.*`. Attach it to an organizational unit, not to CompanyASaaSProd's shared AI account, where Starter traffic may one day need global.
3. **Detection on the bill.** Query 29.1 ([`sql/29-01-global-spend-by-plan.sql`](../ch29-cross-region/sql/29-01-global-spend-by-plan.sql)) reports token spend by plan and scope. It flags any global spend under a restricted plan as `residency_violation = 1`. Run it daily. A flagged row is an incident for the security team, not a cost anomaly.

[`profile_audit.py`](../ch29-cross-region/profile_audit.py) completes the picture. It lists the destination Regions of every system-defined `us.` and `global.` profile, so the IAM allow-list matches the profile, and the US-only claim in the contract matches what AWS publishes.

## 29.6 Lab 29.1: Audit profiles and check residency on the bill

**Status:** [`region_planner.py`](../ch29-cross-region/region_planner.py), [`profile_audit.py`](../ch29-cross-region/profile_audit.py), the policies and Queries 29.1 and 29.2 are [TESTED-OFFLINE]: 6 tests, with botocore Stubber for `ListInferenceProfiles` and DuckDB for the SQL. The live profile listing and the policy effects are [UNTESTED]. Use the IAM policy simulator before you attach a deny policy to a production role.

### Prerequisites

- Python 3.11 with [`requirements.txt`](../requirements.txt) installed.
- For the audit: read access to Bedrock in us-east-1.
- For Query 29.1: the CUR 2.0 table ([Chapter 7](07-cur2-data-exports-athena.md)) with the `iamPrincipal/plan` tag activated ([Chapter 9](09-tagging-strategy.md)).

### Least-privilege permissions

[`iam-policy-lab-29-1.json`](../ch29-cross-region/iam-policy-lab-29-1.json) allows only `bedrock:ListInferenceProfiles` and `bedrock:GetInferenceProfile`. Query 29.1 uses [Chapter 7](07-cur2-data-exports-athena.md)'s operator policy. The two deny policies are artifacts you attach later, not permissions the lab needs.

### Execution

```bash
cd ch29-cross-region
python3 -m pytest -q
python3 region_planner.py
python3 profile_audit.py --allowed us-east-1,us-east-2,us-west-2
```

Run Query 29.1 in Athena with `${restricted_plans}` set to `'enterprise', 'growth'`. Use `run_query_24.sh` from [Chapter 24](24-bedrock-pricing-modes-and-service-tiers.md) as a template.

### Expected output [SIMULATED OUTPUT]

```
[
  {"profile": "us.anthropic.claude-haiku-4-5-20251001-v1:0", "destinations": ["us-east-1", "us-east-2", "us-west-2"], "outside_allowed": []},
  {"profile": "global.anthropic.claude-haiku-4-5-20251001-v1:0", "destinations": ["any-commercial-region"], "outside_allowed": ["any-commercial-region"]},
  ...
]
```

The exact destination list for each profile is whatever AWS publishes on the day you run it. Treat a change as a contract review trigger.

### Cost exposure

None for the audit. Query 29.1 scans one month of CUR, which costs under USD 0.01 at CompanyASaaSProd's size.

### Cleanup

None.

## 29.7 Verification checklist

- [ ] Every tenant has a written allowed scope with its contractual basis, and the routing code reads it.
- [ ] Restricted roles carry the deny-global identity policy, and accounts that must never use global carry the SCP.
- [ ] Region allow-list SCPs were reviewed for their effect on `unspecified` (global) requests.
- [ ] Profile destination Regions are audited monthly, and the IAM allow-lists match them.
- [ ] Query 29.1 runs daily, and any residency violation pages security.
- [ ] Query 29.2 shows no `unexpected` rows: each profile bills at the rate the book's calculators assume.
- [ ] Any move to global is preceded by a measured cache-affinity test (Formula 29.2), not only the price difference.
