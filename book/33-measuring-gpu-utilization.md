# Chapter 33. Measuring GPU Utilization

> **Field decision.** Which utilization metric do we manage to?

## 33.1 The dashboard that says everything is fine

CompanyASaaSProd's ML platform dashboard has one GPU panel: Container Insights `pod_gpu_utilization` for the three GPU pods on the EKS node from [Chapter 13](13-cost-categories-and-split-cost-allocation.md) (a g6.12xlarge with four NVIDIA L4 GPUs, USD 4.6016 an hour). The evaluation job shows 97 to 100 percent whenever it runs. The team calls it "the well-used GPU" and wants to buy a second one so the job finishes sooner.

The panel is correct, and it is the wrong panel. "GPU utilization" on almost every dashboard is the share of time that *any* kernel was running on the GPU. One small kernel that keeps one of the L4's 58 streaming multiprocessors (SMs) busy for the whole minute reads as 100 percent.

This chapter separates the three numbers that are all called utilization, shows how CompanyASaaSProd's three pods look on each, and picks the one CompanyASaaSProd manages to.

## 33.2 Three numbers called utilization

NVIDIA's Data Center GPU Manager (DCGM) defines the metrics; dcgm-exporter publishes them, and CloudWatch Container Insights republishes two of them for EKS [MEASURED: NVIDIA DCGM documentation and Amazon CloudWatch User Guide, retrieved 2026-12-10].

| Metric | DCGM exporter name | Container Insights | What it measures |
|---|---|---|---|
| **GPU busy** | `DCGM_FI_DEV_GPU_UTIL` (same family as `nvidia-smi`) | `pod_gpu_utilization`, `node_gpu_utilization`, `container_gpu_utilization` | Share of time any kernel runs |
| **SM activity** | `DCGM_FI_PROF_SM_ACTIVE` (optional metric) | not published | "The fraction of time at least one warp was active on a multiprocessor, averaged over all multiprocessors" |
| **Tensor activity** | `DCGM_FI_PROF_PIPE_TENSOR_ACTIVE` | `pod_gpu_tensor_core_utilization` and the node and container versions | "The fraction of cycles the tensor (HMMA / IMMA) pipe was active" |

NVIDIA's guidance on SM activity is unusually direct: "A value of 0.8 or greater is necessary, but not sufficient, for effective use of the GPU," and "a value less than 0.5 likely indicates ineffective GPU usage." It also warns that SM activity cannot distinguish a kernel that uses a fifth of the SMs all the time from one that uses all of them a fifth of the time. You need GPU busy alongside it to tell which.

On SageMaker AI endpoints, `GPUUtilization` in `/aws/sagemaker/Endpoints` is the GPU-busy number, reported from 0 to 100 per GPU, so 0 to 400 on a four-GPU instance ([Chapter 31](31-sagemaker-ai-inference-options.md)). Inference-component endpoints add `GPUUtilizationNormalized`, which divides by the GPUs reserved.

None of these three numbers mentions latency or money. A GPU can be 100 percent busy and still be far from the work it could do inside the SLO.

## 33.3 Worked example: three pods, three metrics, one ranking that flips

[`gpu_util.py`](../ch33-gpu-utilization/gpu_util.py) predicts the three metrics for each pod from a simple kernel model:

- A batch of b units takes t(b) = t0 + t1 × b milliseconds.
- GPU busy = arrivals per GPU × t(b) / b, capped at 1.
- SM activity = GPU busy × the share of the 58 SMs one batch fills.
- Tensor activity = SM activity × the tensor share of the precision (low for fp32 kernels, higher for bf16).

The kernel constants are [ILLUSTRATIVE]. Lab 33.1 shows how to replace them with measurements. The pods and their work [ILLUSTRATIVE, from Chapters 13 and 31]:

- **doc-layout** lays out 3.0 million invoice pages a month on 2 GPUs, fp32, one page at a time. SLO: 1,500 ms per page.
- **reranker** reranks 180,000 assistant questions a month (20 passages each) on 1 GPU. SLO: 300 ms.
- **eval-batch** scores 400,000 items a day in a 6-hour window on 1 GPU, fp32, one item at a time. No latency SLO; it must finish in its window.

Each GPU costs USD 1.1504 an hour (a quarter of the node).

```bash
python3 ch33-gpu-utilization/gpu_util.py
```

```
g6.12xlarge node, GPU-hour USD 1.1504 (USD 4.6016 / 4). Monthly mean while running. Kernel model [ILLUSTRATIVE].

  pod         GPU_UTIL  SM_ACT  TENSOR  SLO cap used  USD/month  USD/1k units  floor/1k  verdict
  doc-layout      5.4%    1.9%    0.1%          1.3%      1,680        0.5599   0.00733  idle: consolidate or move (Chapter 34)
  reranker        0.3%    0.3%    0.1%          0.3%        840        4.6655   0.01331  idle: consolidate or move (Chapter 34)
  eval-batch    100.0%   39.7%    1.6%         29.9%        840        0.0691   0.00515  busy but inefficient: batch, precision, kernel
```

Read it column by column:

- **GPU busy** ranks eval-batch first. It is busy for its whole window.
- **SM activity** says that, while busy, eval-batch fills only 40 percent of the SMs. One fp32 item at a time cannot occupy an L4. By NVIDIA's thresholds this is "likely ineffective."
- **Tensor activity** is near zero everywhere, because two of the three pods run fp32 kernels that barely touch the tensor cores.
- **SLO capacity used** (Formula 33.1, next section) is the work done divided by the work the same GPUs could do inside the SLO with the best configuration from the load test. Eval-batch, at 100 percent busy, is doing 30 percent of the work its GPU can do. Batching 32 items in bf16 would finish the same job in 1.8 hours instead of 6.
- **doc-layout and the reranker** are not inefficient while busy; they are almost never busy. Their GPUs are paid for 730 hours a month and work for less than 40 of them.

The ranking flips. By the dashboard's number, eval-batch is the model citizen and doc-layout is "under-utilized." By cost per unit against its own floor, every pod is at least nine times above what its work could cost, for two different reasons.

## 33.4 The decision: manage to cost per unit at the SLO

CompanyASaaSProd manages GPUs to one number per service, and uses the three DCGM metrics as diagnostics.

**Formula 33.1 (the managed metric).**

```
SLO capacity used = units per second done / units per second the allocated GPUs can do at the SLO
USD per 1,000 units = allocated GPU cost / units done × 1,000
floor               = GPU-hour cost / (best units per GPU-hour at the SLO) × 1,000
```

The managed number is USD per 1,000 units, reported next to its floor. The gap between them is the money on the table. SLO capacity used is the same gap expressed as a percentage, and it is the one to alarm on at peak, because it says how close a service is to breaking its SLO.

**Formula 33.2 (the diagnostic gates).** Look at the metrics in this order and stop at the first that fails:

1. **GPU busy below 30 percent:** the capacity is idle. Consolidate pods, move to a smaller instance, or scale down ([Chapter 34](34-right-sizing-accelerated-instances.md) and [Chapter 35](35-autoscaling-and-scale-to-zero.md)). Kernel tuning will not help.
2. **SM activity below half of GPU busy:** the GPU is busy but each kernel fills too little of it. Batch, change precision, or fix the kernel. Buying more GPUs will not help.
3. **SLO capacity used above 70 percent at the weekday peak:** add capacity before the SLO breaks.

A service that passes all three is in band, and its cost per unit is close to its floor.

For the eval team, the answer to "should we buy a second GPU?" is no. The fix is in their code: bf16 and a batch of 32. That gives the same results in less than a third of the time on the same GPU, and frees five hours a day of it. [Chapter 34](34-right-sizing-accelerated-instances.md) takes the freed hours and the idle doc-layout and reranker GPUs, and right-sizes the node.

Two cautions about the floor:

- **The floor is from a load test, not a law.** It is only as good as the best configuration anyone has tried. Record the configuration that set it (precision, batch, server, instance) next to the number, and re-run the load test when the model changes.
- **The floor ignores the SLO at low load.** A service with 0.3 percent SLO capacity used still needs a GPU warm if its SLO is 300 ms and it cannot share one. [Chapter 35](35-autoscaling-and-scale-to-zero.md) prices that minimum.

## 33.5 Get the numbers you need

Container Insights with enhanced observability publishes GPU busy and tensor activity per pod. It does not publish SM activity. To get SM activity, enable `DCGM_FI_PROF_SM_ACTIVE` (it is an optional metric in dcgm-exporter) and scrape it into Amazon Managed Service for Prometheus or CloudWatch, or measure it during the load test with Nsight or DCGM profiling. For managing cost, the load test is usually enough: SM activity is a diagnostic, not a production alarm.

Container Insights also supports sub-minute GPU collection (`accelerated_compute_gpu_metrics_collection_interval`, minimum 1 second) with CloudWatch agent 1.300062.0 or later and the Observability EKS add-on v4.7.0-eksbuild.1 or later. Data is still ingested every minute, but you can read the minimum, maximum and percentiles within each minute. Use it when a one-minute average hides bursts, for example a reranker that is 100 percent busy for 2 seconds and idle for 58.

Query 33.1 computes the managed metric from the bill. It takes each namespace's split cost and unused cost from split cost allocation data ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)) and divides by the units each service counted that month, from `${units_table}`.

```sql
-- excerpt; full query in ch33-gpu-utilization/sql/33-01-gpu-cost-per-unit.sql
SELECT c.namespace, u.unit, u.units,
       ROUND(c.split_cost + c.unused_cost, 2)                               AS gpu_node_cost_usd,
       ROUND(1000 * (c.split_cost + c.unused_cost) / NULLIF(u.units, 0), 4) AS usd_per_1k_units,
       ROUND(1000 * c.split_cost / NULLIF(u.units, 0), 4)                   AS usd_per_1k_units_excl_idle
FROM cost c JOIN ${units_table} u ON u.namespace = c.namespace AND u.billing_period = '${period}'
ORDER BY usd_per_1k_units DESC;
```

Status: [TESTED-OFFLINE] on DuckDB with the [Chapter 13](13-cost-categories-and-split-cost-allocation.md) simulated data; [UNTESTED] on Athena.

Both columns are reported. `usd_per_1k_units` is what the service costs the company; `usd_per_1k_units_excl_idle` is what the team controls with its own requests ([Chapter 13](13-cost-categories-and-split-cost-allocation.md)'s rule).

## 33.6 Lab 33.1: Read the three metrics for your GPU pods

### Prerequisites

- An EKS cluster with Container Insights enhanced observability and the NVIDIA device plugin, in us-east-1.
- Python 3.11+ and boto3.
- For SM activity: dcgm-exporter with `DCGM_FI_PROF_SM_ACTIVE` enabled in its metrics CSV.

### Least-privilege permissions

[`ch33-gpu-utilization/iam-policy-lab-33-1.json`](../ch33-gpu-utilization/iam-policy-lab-33-1.json) allows `cloudwatch:GetMetricData` and `cloudwatch:ListMetrics`, which do not support resource-level permissions, and Athena query actions on the `finops` workgroup only.

### Execution

```bash
python3 ch33-gpu-utilization/pull_gpu_metrics.py --cluster companyasaasprod-ml \
  --pod ingest/doc-layout/doc-layout --pod assistant/reranker/reranker --pod eval/eval-batch/eval-batch
```

The script reads 24 hourly averages of `pod_gpu_utilization` and `pod_gpu_tensor_core_utilization` for each pod and prints the ratio of tensor activity to GPU busy. A ratio near zero on a busy pod means fp32 kernels or tiny batches.

Then load the month's unit counts into a table and run Query 33.1 in Athena.

Status: [`pull_gpu_metrics.py`](../ch33-gpu-utilization/pull_gpu_metrics.py) [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.

### Expected output [SIMULATED OUTPUT]

```
doc-layout   GPU_UTIL    5.6%  tensor   0.1%  tensor/busy 0.018
reranker     GPU_UTIL    0.4%  tensor   0.1%  tensor/busy 0.25
eval-batch   GPU_UTIL   25.0%  tensor   0.4%  tensor/busy 0.016
```

Eval-batch shows 25 percent here because the 24-hour average includes the 18 hours it does not run. Read it at hourly resolution to see the 100 percent window.

### Cost exposure

`GetMetricData` costs USD 0.01 per 1,000 metrics requested; this lab requests 6. Container Insights enhanced observability is billed per observation and is already running if the cluster uses it. An Athena query over one month of CUR scans well under 1 GB.

### Cleanup

Nothing to delete. If you enabled sub-minute GPU collection only for this lab, set the interval back to 60 seconds.

## 33.7 Verification checklist

- [ ] Every GPU service reports USD per 1,000 units next to its floor, and the floor names the load-test configuration that set it.
- [ ] No capacity request is approved on GPU busy alone. The request shows SM activity and SLO capacity used.
- [ ] Services with GPU busy below 30 percent for two weeks are on [Chapter 34](34-right-sizing-accelerated-instances.md)'s right-sizing list.
- [ ] SLO capacity used at the weekday peak is alarmed at 70 percent.
- [ ] Query 33.1's unit counts come from the services' own counters and reconcile with request logs.
