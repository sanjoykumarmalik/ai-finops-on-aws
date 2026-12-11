#!/usr/bin/env python3
"""Lab 33.1: pull a day of Container Insights GPU metrics for each GPU pod and compute the tensor-to-busy
ratio. pod_gpu_utilization is the DCGM GPU_UTIL family; pod_gpu_tensor_core_utilization is tensor-pipe
activity. SM activity is not published by Container Insights; scrape DCGM_FI_PROF_SM_ACTIVE from the
dcgm-exporter if you need it (Section 33.5).
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import argparse
import datetime as dt

import boto3

METRICS = ("pod_gpu_utilization", "pod_gpu_tensor_core_utilization")


def queries(cluster, namespace, pod, container, period=3600):
    dims = [{"Name": "ClusterName", "Value": cluster}, {"Name": "Namespace", "Value": namespace},
            {"Name": "PodName", "Value": pod}, {"Name": "ContainerName", "Value": container}]
    return [{"Id": f"m{i}", "Label": m, "ReturnData": True,
             "MetricStat": {"Metric": {"Namespace": "ContainerInsights", "MetricName": m, "Dimensions": dims},
                            "Period": period, "Stat": "Average"}} for i, m in enumerate(METRICS)]


def pull(cw, cluster, namespace, pod, container, end=None, hours=24):
    end = end or dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    r = cw.get_metric_data(MetricDataQueries=queries(cluster, namespace, pod, container),
                           StartTime=end - dt.timedelta(hours=hours), EndTime=end)
    out = {x["Label"]: x["Values"] for x in r["MetricDataResults"]}
    util, tensor = out.get(METRICS[0], []), out.get(METRICS[1], [])
    mean_util = sum(util) / len(util) if util else 0.0
    mean_tensor = sum(tensor) / len(tensor) if tensor else 0.0
    return {"pod": pod, "gpu_util_pct": mean_util, "tensor_pct": mean_tensor,
            "tensor_per_busy": mean_tensor / mean_util if mean_util else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cluster", default="companyasaasprod-ml")
    ap.add_argument("--pod", action="append", default=[], help="namespace/pod/container")
    a = ap.parse_args()
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    for spec in a.pod or ["ingest/doc-layout/doc-layout", "assistant/reranker/reranker", "eval/eval-batch/eval-batch"]:
        ns, pod, container = spec.split("/")
        r = pull(cw, a.cluster, ns, pod, container)
        print(f"{r['pod']:<12} GPU_UTIL {r['gpu_util_pct']:6.1f}%  tensor {r['tensor_pct']:5.1f}%  "
              f"tensor/busy {r['tensor_per_busy'] if r['tensor_per_busy'] is None else round(r['tensor_per_busy'], 3)}")


if __name__ == "__main__":
    main()
