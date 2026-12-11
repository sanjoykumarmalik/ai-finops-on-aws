#!/usr/bin/env python3
"""Reimplementation of the split cost allocation data algorithm for one
instance-hour, to predict and check what CUR 2.0 will show for pods on a
shared (GPU) node.

Chapter 13, Section 13.4.

Algorithm as documented in the AWS Data Exports User Guide, "Example of split
cost allocation data for accelerated instances" (retrieved 2026-12-10):
  1. Unit weights: GPU 9, and the remaining 1 split CPU 0.9 : memory 0.1
     (a GPU unit "costs 9x as much as a unit of CPU and memory").
     For an instance without accelerators, vCPU : GB weight is 9 : 1.
  2. Rate per unit of resource r = instance hourly cost x w_r / sum_r(w_r x capacity_r).
  3. Each pod's allocated quantity = max(reserved/requested, used) when the
     usage source is Amazon Managed Service for Prometheus or Container Insights.
     For accelerated (GPU, Trainium, Inferentia) instances only the "Resource
     requests" option is supported, so allocation = requests ("Enabling split
     cost allocation data", retrieved 2026-12-10). split() picks the mode from
     the node unless you pass one.
  4. Split cost = allocated x rate.  Unused capacity = max(capacity - sum allocated, 0).
  5. Unused cost per resource is spread over pods in proportion to their
     allocated share of that resource.
Our reading of steps 2 and 5 reproduces the documented per-GPU and per-vCPU
rates of the guide's p3.16xlarge example (USD 0.504 and 0.050). The guide prints
USD 0.00506 per GB-hour of memory; only USD 0.00561 makes the three rates add up
to the USD 10 instance cost, so we treat 0.00506 as a typo.
Status: [TESTED-OFFLINE]. Compare with your own CUR before relying on it.
"""
from dataclasses import dataclass, field

RESOURCES = ("gpu", "vcpu", "memory")


@dataclass
class Pod:
    name: str
    namespace: str
    requested: dict
    used: dict
    hours: float = 1.0          # share of the hour the pod existed

    def allocated(self, mode="max"):
        if mode == "requests":
            return {r: self.requested.get(r, 0) * self.hours for r in RESOURCES}
        return {r: max(self.requested.get(r, 0), self.used.get(r, 0)) * self.hours for r in RESOURCES}


@dataclass
class Node:
    instance_type: str
    hourly_cost: float
    capacity: dict
    pods: list = field(default_factory=list)


def weights(node):
    if node.capacity.get("gpu", 0) > 0:
        return {"gpu": 9.0, "vcpu": 0.9, "memory": 0.1}
    return {"gpu": 0.0, "vcpu": 9.0, "memory": 1.0}


def unit_rates(node):
    w = weights(node)
    denom = sum(w[r] * node.capacity.get(r, 0) for r in RESOURCES)
    return {r: node.hourly_cost * w[r] / denom for r in RESOURCES}


def default_mode(node):
    return "requests" if node.capacity.get("gpu", 0) > 0 else "max"


def split(node, mode=None):
    """Return per-pod rows: split and unused cost by resource, for one hour."""
    mode = mode or default_mode(node)
    rates = unit_rates(node)
    alloc = {p.name: p.allocated(mode) for p in node.pods}
    total_alloc = {r: sum(a[r] for a in alloc.values()) for r in RESOURCES}
    unused = {r: max(node.capacity.get(r, 0) - total_alloc[r], 0) for r in RESOURCES}
    rows = []
    for p in node.pods:
        a = alloc[p.name]
        row = {"pod": p.name, "namespace": p.namespace}
        for r in RESOURCES:
            # if pods over-subscribe a resource, scale so the node is never over-allocated
            scale = min(1.0, node.capacity.get(r, 0) / total_alloc[r]) if total_alloc[r] else 0
            row[f"{r}_split_cost"] = a[r] * scale * rates[r]
            share = a[r] / total_alloc[r] if total_alloc[r] else 0
            row[f"{r}_unused_cost"] = unused[r] * rates[r] * share
        row["split_cost"] = sum(row[f"{r}_split_cost"] for r in RESOURCES)
        row["unused_cost"] = sum(row[f"{r}_unused_cost"] for r in RESOURCES)
        row["total_cost"] = row["split_cost"] + row["unused_cost"]
        rows.append(row)
    return rows, rates, unused


def companyasaasprod_node(eval_running=True, reranker_gpu_request=1):
    """CompanyASaaSProd's ML node: one g6.12xlarge (4 x NVIDIA L4, 48 vCPU, 192 GiB),
    USD 4.6016 per hour On-Demand (Price List, 2026-12-10). Pods are [ILLUSTRATIVE]."""
    pods = [
        Pod("doc-layout-0", "ingest", {"gpu": 2, "vcpu": 16, "memory": 64}, {"gpu": 2, "vcpu": 10, "memory": 40}),
        Pod("reranker-0", "assistant", {"gpu": reranker_gpu_request, "vcpu": 8, "memory": 32}, {"gpu": 1, "vcpu": 3, "memory": 20}),
        Pod("system-daemons", "kube-system", {"gpu": 0, "vcpu": 2, "memory": 4}, {"gpu": 0, "vcpu": 1, "memory": 3}),
    ]
    if eval_running:
        pods.append(Pod("eval-batch-0", "eval", {"gpu": 1, "vcpu": 8, "memory": 32}, {"gpu": 1, "vcpu": 7, "memory": 30}))
    return Node("g6.12xlarge", 4.6016, {"gpu": 4, "vcpu": 48, "memory": 192}, pods)


def main():
    for label, node in (("Eval job running (6 h/day)", companyasaasprod_node(True)),
                        ("Eval job idle (18 h/day)", companyasaasprod_node(False))):
        rows, rates, unused = split(node)
        print(f"{label}: rates per hour GPU {rates['gpu']:.4f}, vCPU {rates['vcpu']:.5f}, "
              f"GiB {rates['memory']:.6f}; unused GPU {unused['gpu']:.0f}, vCPU {unused['vcpu']:.0f}, GiB {unused['memory']:.0f}")
        print(f"  {'pod':16s}{'namespace':13s}{'split':>9s}{'unused':>9s}{'total':>9s}")
        for r in rows:
            print(f"  {r['pod']:16s}{r['namespace']:13s}{r['split_cost']:9.4f}{r['unused_cost']:9.4f}{r['total_cost']:9.4f}")
        print(f"  {'node':29s}{sum(r['split_cost'] for r in rows):9.4f}{sum(r['unused_cost'] for r in rows):9.4f}"
              f"{sum(r['total_cost'] for r in rows):9.4f}")


if __name__ == "__main__":
    main()
