#!/usr/bin/env python3
"""Lab 34.1: confirm the candidate instances' vCPU, memory and accelerators with EC2 DescribeInstanceTypes,
and flag any difference from the shapes right_size.py uses.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS.
"""
import boto3

import right_size as rs


def shapes(ec2, types):
    out = {}
    for page in ec2.get_paginator("describe_instance_types").paginate(InstanceTypes=list(types)):
        for it in page["InstanceTypes"]:
            gpus = sum(g["Count"] for g in it.get("GpuInfo", {}).get("Gpus", []))
            gpu_names = {g["Name"] for g in it.get("GpuInfo", {}).get("Gpus", [])}
            neuron = sum(a["Count"] for a in it.get("NeuronInfo", {}).get("NeuronDevices", []))
            out[it["InstanceType"]] = (it["VCpuInfo"]["DefaultVCpus"], it["MemoryInfo"]["SizeInMiB"] // 1024,
                                       gpus or neuron, (gpu_names.pop() if gpu_names else "Inferentia2" if neuron else None))
    return out


def differences(live, assumed=None):
    assumed = assumed or rs.SHAPES
    return {k: (assumed[k], live.get(k)) for k in assumed if live.get(k, (None,) * 3)[:3] != assumed[k][:3]}


if __name__ == "__main__":
    live = shapes(boto3.client("ec2", region_name="us-east-1"), rs.SHAPES)
    for k, v in sorted(live.items()):
        print(f"{k:<13} vCPU {v[0]:>3}  GiB {v[1]:>4}  accelerators {v[2]} {v[3]}")
    print("differences from right_size.SHAPES:", differences(live) or "none")
