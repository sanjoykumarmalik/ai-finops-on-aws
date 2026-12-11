# Chapter 35. Autoscaling and Scale to Zero

> **Field decision.** What minimum capacity does our SLO actually require?

## 35.1 The floor is the bill

For a small inference service, the autoscaling maximum rarely matters. CompanyASaaSProd's busiest serving pod uses less than 10 percent of one L4 at the weekday peak ([Chapter 34](34-right-sizing-accelerated-instances.md)). The *minimum* is what sets the bill. It is paid every hour, including the 441 hours a month when almost nobody is working.

Minimums are usually chosen by habit: "two of everything," or "scale to zero, it's serverless." This chapter derives the minimum from the SLO. Three things can set it, and the largest wins:

1. **Queueing.** The fewest servers that keep the chance of missing the latency SLO below a target at each hour's load.
2. **Availability.** The servers needed to survive the loss of one instance, *if* the SLO cannot absorb the time it takes to replace it.
3. **Cold start.** Zero is allowed only when the cold-start time fits the SLO, or the requests that hit a cold start are allowed to fail or wait.

## 35.2 Worked example: the floor for doc-layout and the reranker

After [Chapter 34](34-right-sizing-accelerated-instances.md), doc-layout and the reranker share two g6.2xlarge nodes (USD 0.9776 an hour each), one copy of each pod per node. [`min_capacity.py`](../ch35-autoscaling/min_capacity.py) computes each floor.

```bash
python3 ch35-autoscaling/min_capacity.py
```

```
Queueing floor at the busiest hour (Erlang C, P(miss SLO) <= 1%): doc-layout 1 GPU, reranker 1 GPU
Availability floor: 2 nodes. Node g6.2xlarge USD 0.9776/h; business hours 289, off-hours 441 per month; 36,872 assistant questions off-hours.

  P1 2 nodes always                         $   1,427/month  questions missing SLO    0.00/month
  P2 2 nodes business hours, 1 off-hours    $     996/month  questions missing SLO    0.28/month
  P3 2 nodes business hours, 0 off-hours    $     996/month  questions missing SLO    0.00/month  time at zero 8.4e-10
```

**Queueing.** `servers_for_slo()` uses the Erlang C formula for an M/M/c queue. It finds the fewest GPUs for which the chance that a request waits longer than the SLO minus its service time is at most 1 percent. At [Chapter 33](33-measuring-gpu-utilization.md)'s best configuration, one L4 serves 24 reranker questions or 43.6 pages a second. The busiest hour brings 0.23 questions and 3.8 pages a second. One GPU is enough at every hour of the month, for both services. Queueing does not set CompanyASaaSProd's floor.

**Availability.** Two nodes in two Availability Zones let the service survive the loss of one. That matters most when the cost of losing the only node is high. CompanyASaaSProd's two services differ:

- **doc-layout** feeds extraction. CompanyB's SLA is 30 minutes and everyone else's is 4 business hours. Replacing a node takes about 8 minutes [ILLUSTRATIVE: Karpenter launch, image pull and model load; measure your own]. doc-layout can lose its only node and still meet every SLA.
- **The reranker** is interactive, with a 300 ms SLO. Without a node, every question fails until a new one starts.

But the reranker's traffic is not flat. During business hours (weekdays 07:00 to 19:59 US Eastern, 289 hours a month) a lost node would fail many questions. Off-hours it gets 36,872 questions over 441 hours, or about 1.4 a minute. With one node off-hours, a failure stops the reranker for about 8 minutes. At an assumed 0.5 unplanned node replacements per node per year [ILLUSTRATIVE], the expected loss is 0.28 questions a month.

**Cold start.** Policy P3 tries to scale to zero off-hours with a 15-minute scale-in cooldown. It never gets there. With questions arriving 1.4 times a minute, the chance of a 15-minute gap is e^(−1.4 × 15), effectively zero. Scale to zero cannot save money on a service that is never idle for the length of its cooldown.

## 35.3 Formula 35.2: when scale to zero pays

For requests that arrive at random (Poisson) at rate λ per minute, with a scale-in cooldown of c minutes:

```
share of hours at zero     = e^(−λ·c)
cold starts per hour       = 60·λ·e^(−λ·c)
requests hit by cold start = cold starts × (1 + λ × start minutes)
```

The last line assumes that the first request fails and that every request during the start also fails. That is what happens on a SageMaker AI inference component at zero ([Section 35.4](#354-scale-to-zero-on-sagemaker-ai-and-on-eks)). A queue in front of the endpoint turns those failures into waits.

`sparse_ic()` applies it to one ml.g6.xlarge inference component (USD 1.1267 an hour) with a 15-minute cooldown and a 6-minute start [ILLUSTRATIVE]:

```
  Formula 35.2 on one ml.g6.xlarge inference component (cooldown 15 min, start 6 min):
       60 requests/h: always on $822, scale to zero $822; at zero 0%, 0 cold starts, 0 of 43,800 requests fail
        2 requests/h: always on $822, scale to zero $423; at zero 61%, 886 cold starts, 1,063 of 1,460 requests fail
      0.1 requests/h: always on $822, scale to zero $28; at zero 98%, 71 cold starts, 72 of 73 requests fail
```

Three regimes:

- **Busy (one a minute or more).** Scale to zero saves nothing. Set the floor from queueing and availability.
- **Sparse (a few an hour).** Scale to zero halves the cost, but almost three-quarters of requests hit a cold start. It is acceptable only for callers that queue and retry, with an SLO measured in tens of minutes.
- **Rare (a few a day).** Scale to zero saves almost the whole instance. Nearly every request is a cold start, so the caller must expect minutes. This is batch work in disguise: consider asynchronous inference ([Chapter 31](31-sagemaker-ai-inference-options.md)) or a scheduled batch instead.

Lengthening the cooldown trades money for fewer cold starts; shortening it does the opposite. Choose it from the gap distribution of real traffic, not from a default.

## 35.4 Scale to zero on SageMaker AI and on EKS

**SageMaker AI.** Only endpoints that host inference components can scale to zero [MEASURED: SageMaker AI Developer Guide, "Scale an endpoint to zero instances," retrieved 2026-12-10]:

- The endpoint configuration sets `ManagedInstanceScaling` with `MinInstanceCount` 0.
- The inference component's copy count is registered as a scalable target with minimum capacity 0 (`sagemaker:inference-component:DesiredCopyCount`).
- Scale-in uses target tracking on `SageMakerInferenceComponentInvocationsPerCopy`.
- Scale-out from zero needs a step scaling policy and a CloudWatch alarm on `NoCapacityInvocationFailures` in `AWS/SageMaker`. The first request that arrives at zero fails, emits that metric and fires the alarm. Provisioning takes "several minutes," and invocations fail until it finishes.

Asynchronous endpoints ([Chapter 31](31-sagemaker-ai-inference-options.md)) can also scale to zero. They queue requests in S3 instead of failing them, which is why [Chapter 31](31-sagemaker-ai-inference-options.md) preferred them for the GL classifier.

**Amazon EKS.** CompanyASaaSProd's serving runs on EKS. A schedule sets the replica floor (KEDA's cron scaler, [`keda-schedule-reranker.yaml`](../ch35-autoscaling/keda-schedule-reranker.yaml)), and Karpenter removes a node when its last pods leave. Scale to zero on EKS needs an event-driven scaler that counts queued work, such as queue depth. As [Section 35.2](#352-worked-example-the-floor-for-doc-layout-and-the-reranker) showed, the reranker would never reach zero.

## 35.5 The decision

CompanyASaaSProd adopts policy P2:

- Two g6.2xlarge nodes on weekdays from 07:00 to 19:59 US Eastern, one node at all other times. This saves USD 431 a month against two nodes always, at an expected cost of 0.28 failed assistant questions a month.
- Deployments during off-hours use a surge replica, so a rollout never takes the only node down.
- Eval-batch already scales to zero on its own node pool ([Chapter 34](34-right-sizing-accelerated-instances.md)).
- No serving pod scales to zero. Formula 35.2 is applied again when a new model is added. Per-tenant custom models with a few requests a day go to asynchronous inference, not to a real-time endpoint at zero.

Chapters 33 to 35 together took the GPU node from USD 3,359 a month to USD 1,040 (USD 996 for serving and USD 44 for evaluation). They did it without a single change to a latency SLO.

The answer to the field decision: **the minimum is the largest of the queueing floor, the availability floor and the cold-start floor, hour by hour.** For CompanyASaaSProd the queueing floor is never binding, the availability floor binds only during business hours, and the cold-start floor rules out zero for every interactive service.

## 35.6 Prove the schedule ran

Query 35.1 averages running instances by weekday or weekend and by hour of day, from an hourly CUR (`TIME_GRANULARITY = HOURLY`, [Chapter 7](07-cur2-data-exports-athena.md)). Under P2, expect 2.0 in weekday business hours (12:00 to 00:59 UTC in winter, 11:00 to 23:59 UTC in summer; weekday evening hours spill into the next UTC day) and 1.0 at all other times. A `max_instances` above 2 means a scale-out event worth investigating.

```sql
-- excerpt; full query in ch35-autoscaling/sql/35-01-instances-by-hour-of-day.sql
SELECT CASE WHEN date_diff('day', DATE '2024-01-01', CAST(hour_start AS DATE)) % 7 >= 5
            THEN 'weekend' ELSE 'weekday' END AS day_type,
       hour(hour_start) AS hour_utc,
       ROUND(AVG(instance_hours), 2) AS avg_instances,
       ROUND(MAX(instance_hours), 2) AS max_instances
FROM hourly GROUP BY 1, 2 ORDER BY 1, 2;
```

Status: [TESTED-OFFLINE] on DuckDB with simulated hourly data; [UNTESTED] on Athena. The day-of-week test uses `date_diff` from a known Monday because Athena and DuckDB number weekdays differently.

## 35.7 Lab 35.1: Let an inference component scale to zero

### Prerequisites

- A SageMaker AI endpoint in us-east-1 that hosts an inference component named `companyasaasprod-<something>`, with `ManagedInstanceScaling` `MinInstanceCount` set to 0 in its endpoint configuration.
- Python 3.11+ and boto3.
- Callers that retry on failure. The first request at zero fails by design.

### Least-privilege permissions

[`ch35-autoscaling/iam-policy-lab-35-1.json`](../ch35-autoscaling/iam-policy-lab-35-1.json) allows Application Auto Scaling actions only in the `sagemaker` service namespace. It allows alarm actions only on alarms named `companyasaasprod-*-no-capacity`, and the SageMaker calls Application Auto Scaling makes only on `companyasaasprod-*` inference components. It also allows creating the service-linked role for SageMaker endpoint scaling.

### Execution

```bash
python3 ch35-autoscaling/scale_to_zero.py --ic companyasaasprod-gl-companyd
```

The script registers the scalable target (minimum 0, maximum 2), adds the target-tracking and step policies, and creates the alarm. AWS's example alarm uses `GreaterThanThreshold` with a threshold of 1, which waits for a second failed request within the minute. The lab uses `GreaterThanOrEqualToThreshold` so that the first failure wakes the component.

After the cooldown, send one request, watch it fail with a capacity error, and time how long it takes until requests succeed. That time is the `start_min` for Formula 35.2.

Status: [`scale_to_zero.py`](../ch35-autoscaling/scale_to_zero.py) [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS. [`keda-schedule-reranker.yaml`](../ch35-autoscaling/keda-schedule-reranker.yaml) [UNTESTED].

### Expected output [SIMULATED OUTPUT]

```
arn:aws:autoscaling:us-east-1:111122223333:scalingPolicy:...:resource/sagemaker/inference-component/companyasaasprod-gl-companyd:policyName/companyasaasprod-gl-companyd-from-zero
```

### Cost exposure

The policies and alarm cost USD 0.10 a month for one standard-resolution alarm. The inference component's instance is billed while it runs, including while it starts: one ml.g6.xlarge is USD 1.1267 an hour.

### Cleanup

```bash
python3 ch35-autoscaling/scale_to_zero.py --ic companyasaasprod-gl-companyd --delete
```

## 35.8 Verification checklist

- [ ] Every serving pod's minimum is written down with the floor that sets it: queueing, availability or cold start.
- [ ] The availability floor is justified by the SLO's tolerance for replacement time, hour by hour, not by habit.
- [ ] No interactive service scales to zero. Any service that does has callers that retry or queue.
- [ ] Cooldowns are set from the measured gap distribution, and Formula 35.2 is recomputed when traffic changes.
- [ ] Query 35.1 shows the schedule ran in the last month.
