# Chapter 27. Prompt Caching

> **Field decision.** Which prompt prefixes should be cached, and is the cache-write premium recovered?

## 27.1 A cache is a bet on the next request

Prompt caching stores the model's processed state for a prompt prefix. If a later request sends the same prefix before the entry expires, the model reads it instead of recomputing it. On Claude Haiku 4.5 in us-east-1, a cache read costs USD 0.11 per million tokens, one tenth of the USD 1.10 input price. Writing the entry costs more than not caching at all: USD 1.375 per million for a 5-minute entry and USD 2.20 for a 1-hour entry [MEASURED, Price List 2026-12-10].

So every cache write is a bet that another request with the same bytes will arrive in time. This chapter shows how to price that bet per tenant, how to design prefixes that win it without mixing tenants' data, and how to check from logs that the bet paid.

Six facts from the User Guide set the rules:

- **Minimum size, cumulative.** A cache checkpoint must sit after at least a model-specific number of tokens. That is 4,096 for Claude Haiku 4.5, 512 for Claude Haiku 5.5 and Sonnet 5.5, and 1,000 for Nova models. The count is cumulative across `tools`, `system` and `messages`, in that order. A model accepts at most four checkpoints per request.
- **TTL.** Entries live 5 minutes by default, and the TTL resets on every hit. Claude models also offer 1 hour (`"ttl": "1h"` in the `cachePoint`). Nova models offer 5 minutes only and reject the `ttl` field.
- **Hits are not guaranteed.** An entry is stored on the server that processed the request. A later request can read it only if the same server handles it before the entry expires. The guide warns that cross-Region inference at times of high demand "may lead to increased cache writes."
- **On-demand only.** Batch inference does not use prompt caching ([Chapter 28](28-batch-inference.md)).
- **Quota.** Cache reads do not count against the tokens-per-minute quota. Cache writes do ([Chapter 26](26-prompt-and-output-token-budgets.md)).
- **Nova writes are free.** Nova Lite's cache-write price is USD 0, and reads cost a quarter of input. For Nova, caching a stable prefix of at least 1,000 tokens never costs more than not caching it.

## 27.2 Pricing the bet

**Formula 27.1** gives the expected cost per request of a P-token prefix:

- uncached: P × p_in
- cached: P × (h × r_read + (1 − h) × r_write)

The hit rate h depends on how often the same prefix arrives. Assume a tenant sends λ requests per minute as a Poisson process. A request hits if another request with the same prefix arrived within the TTL τ, and if it reached the server that holds the entry:

  h = a × (1 − e^(−λτ))

Here a is *server affinity*. AWS does not publish it, so calibrate it: for a high-volume prefix, the measured read share approaches a. [`cache_planner.py`](../ch27-prompt-caching/cache_planner.py) uses a = 0.90 [ILLUSTRATIVE] and averages h over the 730 hours of CompanyASaaSProd's traffic shape, weighted by requests. A tenant that is busy at 11:00 and silent at 03:00 hits by day and writes by night.

**Formula 27.2** gives the break-even hit rate:

  h* = (r_write − p_in) ÷ (r_write − r_read)

For Claude Haiku 4.5, h* is 21.7 percent for 5-minute entries and 52.6 percent for 1-hour entries. A 1-hour entry costs twice the input price to write, so it must be read more than half the time. It also stays alive twelve times longer, so it reaches that hit rate at much lower traffic.

## 27.3 Worked example: a tenant context block

CompanyASaaSProd's enterprise tenants asked for general-ledger (GL) coding hints on extracted lines. The model needs each tenant's supplier aliases and an excerpt of its chart of accounts, a 5,200-token *tenant context* block [ILLUSTRATIVE]. Product's question is what the block costs.

The shared prefix (instructions and field descriptions, [Chapter 26](26-prompt-and-output-token-budgets.md)) is 1,000 tokens. That is under Claude Haiku 4.5's 4,096-token minimum, so it cannot be cached on its own. The checkpoint goes after the tenant block, where the cumulative prefix is 6,200 tokens. Each tenant therefore has its own cache entry, and each tenant's hit rate depends on its own traffic.

```bash
python3 ch27-prompt-caching/cache_planner.py
```

```
Break-even hit rate (Formula 27.2): 5m 21.7%, 1h 52.6%; affinity 0.9; prefix 6200 tokens

tenant        invoices  hit 5m  hit 1h  uncached       5m       1h  choice
t-companyb     600,000   90.0%   90.0%     4,172      897    1,210  cache 5m
t-companyc     250,000   89.9%   90.0%     1,738      375      504  cache 5m
t-companyd      50,000   87.1%   90.0%       348       86      101  cache 5m
t-lt000         16,314   79.9%   89.8%       113       38       33  cache 1h
t-lt010          4,872   57.6%   87.7%        34       20       11  cache 1h
t-lt100            573   11.8%   66.2%         4        4        3  cache 1h
t-lt411            126    2.8%   27.1%         1        1        1  uncached
long tail: 412 tenants -> 165 cache 1h, 247 uncached

Tenant-context prefix, all tenants: uncached $8,344/month; chosen $2,491/month (70% lower)
```

Monthly USD. Prices are [MEASURED]. The volume split of the long tail (a Zipf-like distribution of 412 tenants), the context size and the affinity are [ILLUSTRATIVE].

- **Caching changes the product decision.** Uncached, GL hints cost USD 8,344 a month, about USD 0.007 per invoice. Cached, they cost USD 2,491. The feature that looked expensive is affordable, but only with a per-tenant TTL policy.
- **Busy tenants want 5 minutes, quiet tenants want 1 hour, and the smallest want nothing.** At CompanyB's volume, both TTLs hit nearly every time, so the cheaper write wins. For a tenant with a few hundred invoices a month, only the 1-hour TTL keeps the entry alive between invoices. For 247 long-tail tenants, any write is mostly wasted.
- **Affinity is the number to measure first.** At a = 0.7, every hit rate in the table falls by more than a fifth. Another 71 long-tail tenants move to uncached, and the saving falls from 70 percent to 47 percent. Run the planner with `--affinity` set to the read share you measured for CompanyB.

The same arithmetic gives a second, simpler win. Claude Sonnet 5.5 has a 512-token minimum, so the shared 1,000-token prefix (1,300 Sonnet tokens) can be cached alone, in one entry for everyone. On [Chapter 25](25-model-selection-and-routing.md)'s policy D, which makes about 473,000 Sonnet attempts a month, a 90 percent hit rate saves about USD 1,100 a month. That is because Sonnet 5.5's cache read costs USD 0.11 per million, 5 percent of its input price.

## 27.4 Tenant-safe prefix design

A cache is keyed on exact bytes. That makes it safe in one sense: a request can read an entry only by sending the same prefix, so it cannot read another tenant's context without already having it. The risk is your prompt assembly code. If a bug puts tenant A's aliases into tenant B's prompt, the leak happens with or without caching. Caching makes it cheap to repeat.

[`prompt_builder.py`](../ch27-prompt-caching/prompt_builder.py) enforces four rules:

1. **Order by scope.** The shared block comes first, then the tenant block, then the cache point, then the document. The document is never cached. Nothing per-request appears before the cache point: no timestamps, request IDs, or "today is" lines. Any of those makes every prefix unique, so every request pays the write premium and never reads.
2. **Tenant block by tenant ID, verified.** The block is loaded by the request's `tenant_id`. It must start with that tenant's marker and contain no other tenant's marker. Otherwise `TenantContextError` stops the request.
3. **Model rules in code.** The builder skips the cache point when the cumulative prefix is under the model's minimum, because the write would be refused or wasted. It sends `ttl` only to models that accept it.
4. **Fingerprint the prefix.** The builder puts a SHA-256 fingerprint of the cached bytes in `requestMetadata`. If a tenant shows more than one fingerprint in a day, its prefix is drifting, and drift turns reads into writes.

The User Guide does not state how cache entries are isolated between AWS accounts. CompanyASaaSProd's design does not depend on cross-account isolation, because tenant contexts are never shared. If your design does depend on it, ask AWS before relying on it.

## 27.5 Measure whether the bet paid

The Converse response reports `cacheReadInputTokens` and `cacheWriteInputTokens` separately from `inputTokens`. [Chapter 12](12-joining-telemetry-to-the-bill.md)'s view keeps them as separate columns. Query 27.1 ([`sql/27-01-cache-by-tenant.sql`](../ch27-prompt-caching/sql/27-01-cache-by-tenant.sql)) computes the following per tenant and day:

- the hit share: reads ÷ (reads + writes);
- the saving: the cached tokens at the input price, minus what the reads and writes actually cost.

It sorts the losers first. A tenant with a negative saving on most days should move to the 1-hour TTL or stop caching. Run the planner again with its measured hit rate.

```
tenant_id        day  requests  read_tokens  write_tokens  hit_share  saving_usd
  t-companyd 2026-11-19      5            0         30000     0.0000     -0.0083
  ...
  t-companyb 2026-11-11     50       300000             0     1.0000      0.2970
```

That is [SIMULATED OUTPUT]. The test fixture marks CompanyB's requests as reads and CompanyD's as writes to check the sign of the saving.

## 27.6 Lab 27.1: Plan, build and probe a cache

**Status:** [`cache_planner.py`](../ch27-prompt-caching/cache_planner.py), [`prompt_builder.py`](../ch27-prompt-caching/prompt_builder.py), [`cache_probe.py`](../ch27-prompt-caching/cache_probe.py) and Query 27.1 are [TESTED-OFFLINE]: 6 tests, with botocore Stubber for `Converse` and DuckDB for the SQL. The live probe is [UNTESTED].

### Prerequisites

- Python 3.11 with [`requirements.txt`](../requirements.txt) installed.
- For the probe: model access to Claude Haiku 4.5 through the `us.` inference profile in us-east-1.

### Least-privilege permissions

[`iam-policy-lab-27-1.json`](../ch27-prompt-caching/iam-policy-lab-27-1.json) allows `bedrock:InvokeModel` on the Claude Haiku 4.5 US inference profile. It allows the foundation model behind it only through a `us.` profile. Query 27.1 uses [Chapter 12](12-joining-telemetry-to-the-bill.md)'s Athena permissions.

### Execution

```bash
cd ch27-prompt-caching
python3 -m pytest -q
python3 cache_planner.py --affinity 0.9
python3 cache_planner.py --affinity 0.7
python3 cache_probe.py --ttl 5m
```

The probe sends the same synthetic prefix (about 4,800 tokens, over the 4,096 minimum) twice, two seconds apart, with a 50-token output cap.

### Expected output [SIMULATED OUTPUT]

```
[
  {"call": 1, "input": 6, "cache_write": 4890, "cache_read": 0},
  {"call": 2, "input": 6, "cache_write": 0, "cache_read": 4890}
]
```

If the second call writes again, run it once more. A hit is not guaranteed, because the request may reach a different server. Repeated writes mean the prefix differs between calls or falls under the minimum.

### Cost exposure

Two calls: one 4,890-token write at USD 1.375 per million and one read at USD 0.11 per million, plus a few input and output tokens. That is under USD 0.01. The 1-hour variant writes at USD 2.20 per million, still under USD 0.02.

### Cleanup

None. Cache entries expire on their own after the TTL.

## 27.7 Verification checklist

- [ ] Every cached prefix meets the model's cumulative minimum, and nothing per-request appears before its cache point.
- [ ] The TTL per tenant (or prefix) comes from Formula 27.1 with measured traffic and a calibrated affinity, not a global setting.
- [ ] Tenant blocks are loaded by tenant ID and checked for foreign markers before every request.
- [ ] Prefix fingerprints are logged, and more than one per tenant per day raises an alert.
- [ ] Query 27.1 runs weekly, and tenants with a negative saving are re-planned.
- [ ] Nova prompts with a stable prefix of at least 1,000 tokens use explicit cache points, because writes are free.
