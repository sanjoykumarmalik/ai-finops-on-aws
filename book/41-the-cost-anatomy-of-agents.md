# Chapter 41. The Cost Anatomy of Agents

> **Field decision.** Which tasks justify an agent rather than a fixed workflow?

## 41.1 What an agent bills for

CompanyASaaSProd's validation rules raise about 54,000 invoice exceptions a month ([Chapter 4](04-the-running-workload-companyasaasprod.md)). Each one is a duplicate, a price variance, a missing purchase order, a tax or coding problem, a change to a supplier's bank details, or something else. Since launch, one agent has handled all of them. It runs Claude Haiku 4.5 on Amazon Bedrock AgentCore Runtime and calls 14 ERP tools through AgentCore Gateway. It remembers each tenant's past resolutions in AgentCore Memory. Whatever it cannot resolve goes to an AP specialist.

[Chapter 5](05-how-aws-bills-ai.md) put a placeholder of USD 3,240 a month on this agent. This chapter replaces it with a measured anatomy and then asks the field decision for each exception category.

An agent task is a loop. On every turn, the model reads the whole conversation so far, chooses a tool, and the tool's result joins the conversation. That shape makes each AgentCore and Bedrock charge behave differently:

| Component | Billed by | Price, us-east-1, 2026-12-10 [MEASURED] | Behaves like |
|---|---|---|---|
| Model input (Claude Haiku 4.5) | Tokens | USD 1.10 per 1M; cached prefix USD 0.11 per 1M | Grows every turn with the history |
| Model output | Tokens | USD 5.50 per 1M | Constant per turn |
| AgentCore Runtime CPU (v2, arm) | vCPU-hours of *active* processing, per second | USD 0.1276 per vCPU-hour | Free while waiting on the model or a tool |
| AgentCore Runtime memory (v2) | GB-hours for the session's life, per second, 128 MB minimum | USD 0.0169 per GB-hour | Billed while idle until the session ends |
| AgentCore Gateway | Tool invocations (ListTools, InvokeTool, Ping) | USD 0.005 per 1,000 | Per tool call |
| AgentCore Memory, short-term | GB ingested, 12 KB minimum per event | USD 1.00 per GB | Per event |
| AgentCore Memory, long-term | Records stored per month; retrievals | USD 0.75 per 1,000 records a month; USD 0.50 per 1,000 retrievals | Accumulates with retention |
| Observability | CloudWatch Logs ingestion (spans, logs) | USD 0.50 per GB | Per turn |
| Tools | AWS Lambda (arm) | USD 0.0000133334 per GB-second; USD 0.20 per 1M requests | Per tool call |

The AgentCore pricing page states the two Runtime rules that matter here. CPU "scales to zero during I/O wait", so time spent waiting on Bedrock or the ERP is free for CPU. Memory is billed for the session's whole life, including idle time between invocations, until the session terminates; Runtime v2 reclaims idle memory after 120 seconds. A session ends when the caller stops it or at the idle timeout, which `CreateAgentRuntime` sets in `lifecycleConfiguration.idleRuntimeSessionTimeout` (default 900 seconds).

## 41.2 Formula 41.1: one task

For a task of *n* model turns, turn *i* = 1 … *n*:

```
tokens(i) = prefix × cache_read
          + (payload + (i − 1) × (tool_result + output)) × input
          + output × output_price
per turn  = tokens(i) + gateway call + tool Lambda + short-term memory events + spans and logs
per task  = Σ per turn + active vCPU-seconds × vCPU price + session GB-seconds × memory price
          + long-term memory retrievals and storage
```

CompanyASaaSProd's profile [ILLUSTRATIVE, from its November traces] is as follows. The cached prefix is 4,600 tokens: the system prompt plus 14 tool schemas. Because it is above Haiku 4.5's 4,096-token caching minimum ([Chapter 27](27-prompt-caching.md)), it is a cache read on every turn. The exception payload is 1,200 tokens. Each turn adds a 600-token tool result and 250 output tokens. A turn takes 2.8 seconds of model time and 0.9 seconds of tool time, with the CPU active 10 percent of that wall time. The session holds 1.5 GB of memory.

```bash
python3 ch41-agent-anatomy/agent_anatomy.py
```

```
One task of 9 turns, by component (Formula 41.1):
  model input                    $0.04554   68.5%
  model output                   $0.01237   18.6%
  model cached prefix            $0.00455    6.9%
  memory (long-term)             $0.00320    4.8%
  runtime memory                 $0.00023    0.4%
  memory (short-term events)     $0.00022    0.3%
  observability (spans, logs)    $0.00014    0.2%
  runtime vCPU                   $0.00012    0.2%
  gateway + tool Lambda          $0.00007    0.1%
  total                          $0.06645
  18 turns cost $0.2054 = 3.09x 9 turns; leaving the session to time out adds $0.00131
  missing_po: cost at mean steps $0.0908; expected over the step distribution $0.1119
```

Four lessons come out of these lines.

1. **Tokens are 94 percent of the agent.** AgentCore Runtime, Gateway, and observability together are under 1 percent at CompanyASaaSProd's scale. Because Runtime bills CPU only while it is active, an agent that mostly waits for a model costs almost nothing to host. Optimize the conversation, not the container.
2. **Cost is quadratic in turns.** Every turn re-reads the whole history, so an 18-turn task costs 3.1 times a 9-turn task, not 2 times. Fewer turns save more than proportionally. Pruning or summarizing the history ([Chapter 42](42-controlling-agent-loops.md)) attacks the quadratic term.
3. **Expected cost is not cost at the mean.** Agent step counts are heavy-tailed. CompanyASaaSProd's traces fit a lognormal distribution with σ = 0.6. Because cost is convex in turns, the expected cost of a missing-PO task, averaged over the distribution, is USD 0.112. The cost of a task at the mean of 11 turns is USD 0.091. Budget with the distribution, never with an average task.
4. **Long-term memory accumulates.** Each task writes 0.3 records, and CompanyASaaSProd keeps them 12 months. At steady state that is about 194,000 records, costing USD 146 a month, or 5 percent of the agent. Retention is a cost decision.

Stopping the session explicitly saves USD 0.0013 a task, or about USD 70 a month. It is not much, but `StopRuntimeSession` costs one line of code. The saving would be larger on Runtime v1, which does not reclaim idle memory, or with a larger memory footprint.

## 41.3 Formula 41.2: agent or workflow, per category

The agent is not the only way to resolve an exception. A **fixed workflow**, a Step Functions state machine that calls the same Lambda tools in a fixed order with at most one model call, resolves the predictable cases for a fraction of a cent. The comparison must count what happens when automation fails:

```
total per exception = automation
                    + (1 − resolved − wrong) × human cost        (USD 12, Chapter 4)
                    + wrong × cost of a wrong resolution          (USD 60: reversal, supplier contact, re-post)
CPSO = total / (1 − wrong)
```

CompanyASaaSProd ran both paths in shadow on the same 6,000 November exceptions to measure resolved and wrong rates per category [ILLUSTRATIVE]. It also tried a third path: **workflow first, then the agent on what the workflow could not resolve**. Those residual cases are harder, so the agent resolves fewer of them and takes 30 percent more turns.

```
Per category, Formula 41.2 (USD per exception; CPSO per correctly resolved exception):
  category        path                  automation resolved  wrong   total    CPSO
  duplicate       workflow                  0.0003    95.0%  0.50%   0.840   0.844
  duplicate       agent                     0.0252    96.0%  2.00%   1.465   1.495
  duplicate       workflow, then agent      0.0019    96.8%  0.59%   0.669   0.673  <- choose
  price_variance  workflow                  0.0004    88.0%  0.50%   1.680   1.689
  price_variance  agent                     0.0440    93.0%  2.00%   1.844   1.882
  price_variance  workflow, then agent      0.0079    93.2%  0.73%   1.177   1.186  <- choose
  missing_po      workflow                  0.0043    35.0%  0.50%   8.044   8.085
  missing_po      agent                     0.1119    72.0%  2.50%   4.672   4.792
  missing_po      workflow, then agent      0.1128    73.7%  2.11%   4.283   4.375  <- choose
  tax_coding      workflow                  0.0043    40.0%  1.00%   7.684   7.762
  tax_coding      agent                     0.0817    70.0%  2.50%   4.882   5.007
  tax_coding      workflow, then agent      0.0771    72.5%  2.48%   4.571   4.687  <- choose
  vendor_master   human                     0.0001     0.0%  0.00%  12.000  12.000  <- choose
  other           workflow                  0.0040     5.0%  0.50%  11.644  11.703
  other           agent                     0.1987    55.0%  3.00%   7.039   7.256  <- choose
  other           workflow, then agent      0.2755    54.1%  3.33%   7.379   7.634
```

(The `human` rows for the other categories, at USD 12.00, are omitted.)

Read it from the right. In every category, the automation column is a rounding error next to the human and error columns. The agent's USD 0.11 per missing-PO exception is less than 1 percent of the specialist's USD 12. **What decides the path is resolution rate and error rate, not the AWS bill.**

- **Predictable categories (duplicates, price variances): workflow first.** The agent resolves only slightly more than the workflow, and its free-form reasoning makes four times as many wrong resolutions. Each wrong one costs USD 60. Run alone, the agent loses to the workflow on duplicates (USD 1.50 against USD 0.84 CPSO). As a fallback on the 4.5 percent the workflow leaves, it earns its place.
- **Open-ended categories (missing PO, tax and coding): workflow, then agent.** The workflow can only chase a requester. The agent can search receipts, match partial deliveries and propose a coding with evidence, which doubles the resolution rate. Running the workflow first removes the easy third of cases at a fraction of a cent.
- **Novel exceptions ("other"): agent alone.** The workflow resolves 5 percent, so running it first only adds turns to the agent's harder residual.
- **Bank-detail changes: neither.** Segregation of duties requires a person to approve a change to a supplier's bank details, whatever it costs. Today the agent spends about three turns discovering that, at USD 0.019 a task (USD 123 a month), before handing off. Routing these exceptions straight to the queue by rule saves the money and, more importantly, keeps an agent's hands off a payment control.

The answer to the field decision: **an agent is justified where the path to resolution is not known in advance and it resolves materially more than a workflow; even there, put a workflow in front of it to take the predictable cases. Where a workflow resolves almost as much, the agent's higher error rate makes it more expensive, not less.** Check this with Formula 41.2 per category, using shadow-run resolution and error rates. Do not decide it per product.

## 41.4 Reconciling to Chapter 5

```
Today (agent on every exception, sessions time out): AgentCore + model spend $3,833/month (Chapter 5 placeholder $3,240); total incl. people and errors $239,575/month
Chosen paths: automation spend $2,877/month; total $215,161/month; CPSO $4.038 per correctly resolved exception
Today's CPSO $4.528; saving $24,414/month
```

[Chapter 5](05-how-aws-bills-ai.md)'s placeholder was 15 percent low. It priced an average task and missed both the heavy tail and long-term memory. With the chosen paths, AWS spend on exception automation falls by USD 956 a month. The total cost of exceptions, including specialists and wrong resolutions, falls by USD 24,414 a month, and CPSO falls from USD 4.53 to USD 4.04. Of that saving, 96 percent is people and error cost, not AWS. That is why the CPSO decision must not be made from the AWS bill alone.

These are [ILLUSTRATIVE] shadow-run numbers. Before switching, CompanyASaaSProd confirms the wrong-resolution rates with a production sample ([Chapter 43](43-evaluation-economics.md)), because the decision is most sensitive to them. At a USD 60 error cost, one point of wrong rate is worth USD 0.60 an exception, which is more than five agent tasks.

## 41.5 Prove it in production

Query 41.1 splits the agent's CUR 2.0 cost into components and divides by resolved exceptions. AgentCore line items have product code `AmazonBedrockAgentCore` and usage types such as `USE1-Runtime:Consumption-based:vCPU-v2`. Model tokens are attributed with the agent's IAM principal tag ([Chapter 9](09-tagging-strategy.md)).

```sql
-- excerpt; full query in ch41-agent-anatomy/sql/41-01-agent-cost-by-component.sql
SELECT component, ROUND(cost_usd, 2) AS cost_usd,
       ROUND(cost_usd / SUM(cost_usd) OVER (), 4) AS share,
       ROUND(1000 * cost_usd / NULLIF(resolved.n, 0), 4) AS usd_per_1k_resolved
FROM cost CROSS JOIN resolved ORDER BY cost_usd DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated data; [UNTESTED] on Athena.

If `runtime memory` is a large share, look for sessions that are never stopped. If `memory` is growing month over month, look at long-term retention.

## 41.6 Lab 41.1: Measure one agent session's cost

### Prerequisites

- An AgentCore Runtime agent (CompanyASaaSProd's is `companyasaasprod_exception_agent`) whose code logs one `model_call` record per Converse call. Each record carries `session_id`, `input_tokens`, `output_tokens` and `cache_read_tokens` ([Chapter 11](11-application-telemetry.md)).
- A CloudWatch Logs log group for usage logs, and Python 3.11+ with boto3.

### Least-privilege permissions

[`ch41-agent-anatomy/iam-policy-lab-41-1.json`](../ch41-agent-anatomy/iam-policy-lab-41-1.json) covers several actions:

- `InvokeAgentRuntime` and `StopRuntimeSession` on the agent.
- The CloudWatch Logs delivery actions for one named source and destination. The resource-policy actions let the delivery write to the log group.
- `StartQuery` and `GetQueryResults` on the two log groups.

If `PutDeliverySource` is denied for `bedrock-agentcore:AllowVendedLogDeliveryForResource`, add that action on the runtime. The Service Authorization Reference lists it for Memory resources only, as of 2026-12-10.

### Execution

```bash
# 1. deliver USAGE_LOGS to a log group (once)
python3 ch41-agent-anatomy/agent_session_cost.py --runtime-arn RUNTIME_ARN \
  --usage-log-group /aws/vendedlogs/bedrock-agentcore/companyasaasprod-exception-agent-usage \
  --agent-log-group /companyasaasprod/exception-agent --enable LOG_GROUP_ARN
# 2. run sample exceptions; each session is stopped when its task ends
python3 ch41-agent-anatomy/agent_session_cost.py --runtime-arn RUNTIME_ARN \
  --usage-log-group ... --agent-log-group ... sample-exceptions.json
# 3. an hour later, price each session
python3 ch41-agent-anatomy/agent_session_cost.py --runtime-arn RUNTIME_ARN \
  --usage-log-group ... --agent-log-group ...
```

Usage logs record `agent.runtime.vcpu.hours.used` and `agent.runtime.memory.gb_hours.used` per session at 1-second granularity. They can arrive up to 60 minutes late.

Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
exc-E-1001-3f9c…: 9 turns, 33 s, $0.0628 (runtime vCPU $0.00012, runtime memory $0.00023, model input $0.04554, model cached prefix $0.00455, model output $0.01237)
exc-E-1002-a71d…: 4 turns, 15 s, $0.0186 (runtime vCPU $0.00005, runtime memory $0.00010, model input $0.01089, model cached prefix $0.00202, model output $0.00550)
```

Compare the measured per-session cost with Formula 41.1's prediction for the same number of turns. A large gap in model input usually means the history is bigger than assumed, for example from verbose tool results. A large gap in runtime memory means sessions are not being stopped.

### Cost exposure

Ten sample exceptions cost under USD 1 in model tokens. Usage logs are a few KB per session, and CloudWatch Logs ingestion is USD 0.50 per GB. Logs Insights queries are billed per GB scanned (USD 0.005 per GB) and stay under a cent here.

### Cleanup

Delete the delivery, delivery source and delivery destination (`DeleteDelivery`, `DeleteDeliverySource`, `DeleteDeliveryDestination`). Keep them if Query 41.1's runtime lines will be reconciled monthly. Set a retention period on the usage log group.

## 41.7 Verification checklist

- [ ] Every agent's cost is broken down by component, and model tokens are known to dominate (or not) from measurement.
- [ ] Agent budgets use the step distribution, not the mean task.
- [ ] Every session is stopped when its task ends, and the idle timeout is set deliberately.
- [ ] Long-term memory has a retention period chosen for cost and value.
- [ ] For each task category, the agent was compared with a fixed workflow and with workflow-then-agent on resolution rate, error rate and total cost, including people.
- [ ] Controls that require a person (payments, bank details, approvals) are routed by rule, never discovered by the agent.
