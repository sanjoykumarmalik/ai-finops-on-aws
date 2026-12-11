#!/usr/bin/env python3
"""Hosting per-tenant GL models: dedicated endpoints, one multi-model endpoint (MME), or inference
components (ICs) for the largest tenants plus an MME for the rest. Chapter 32.

Product wants a GL model tuned to each tenant's chart of accounts: 415 models (CompanyB, CompanyC, CompanyD and
412 long-tail tenants). The models are small gradient-boosted classifiers (MODEL_MB each) and need a
VPC (Chapter 31), so serverless is out, and 415 serverless endpoints would exceed the 50 per Region.

  A dedicated  every tenant gets 1 x ml.c7i.xlarge async (the Chapter 31 choice); cost scales with tenants
  B all IC     one inference component per tenant on a shared endpoint; each copy reserves cores and memory
  C/D mme      one real-time MME on 2 instances; models load from S3 on first use and are evicted when
               memory runs short; a request for an evicted model waits for a cold load
  E tiered     the three named tenants as ICs on 2 x m7i.xlarge; the long tail on an MME
Cold loads are estimated by replaying a day of requests through an LRU cache of the instance's model
memory (deterministic; the real eviction policy is not documented in detail).
Prices: batch5 snapshot [MEASURED]. Model sizes, memory budget, volumes: [ILLUSTRATIVE].
Status: [TESTED-OFFLINE].
"""
import argparse
import collections
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "ch27-prompt-caching")]
import cache_planner as cpl  # noqa: E402  (the Chapter 27 long-tail volume distribution)
import companyasaasprod_traffic as lt  # noqa: E402
from tiered_prices import BATCH5, Tiers  # noqa: E402

SM = "AmazonSageMaker"
MODEL_MB = 25
MODEL_MEMORY_MB = {"ml.c7i.xlarge": 4500, "ml.m7i.xlarge": 11000}   # memory left for models after OS and server
NAMED = {"t-companyb": 600_000, "t-companyc": 250_000, "t-companyd": 50_000}


def tenants():
    return {**NAMED, **cpl.long_tail()}


def day_of_requests(vols, seed=32):
    """One weekday's requests, in random order, by tenant (volume / 21.7 weekdays)."""
    r = random.Random(seed)
    reqs = [t for t, v in vols.items() for _ in range(int(round(v / 21.7)))]
    r.shuffle(reqs)
    return reqs


def lru_cold_loads(reqs, capacity_models):
    cache, cold = collections.OrderedDict(), collections.Counter()
    for t in reqs:
        if t in cache:
            cache.move_to_end(t)
        else:
            cold[t] += 1
            cache[t] = True
            if len(cache) > capacity_models:
                cache.popitem(last=False)
    return cold


def mme(t, vols, instance, instances=2):
    cap_per_instance = MODEL_MEMORY_MB[instance] // MODEL_MB
    reqs = day_of_requests(vols)
    # requests spread over instances; each instance holds its own cache of the models it has served
    cold = collections.Counter()
    for i in range(instances):
        cold += lru_cold_loads(reqs[i::instances], cap_per_instance)
    usd = instances * t.unit(SM, f"USE1-Host:{instance}") * lt.HOURS
    return {"usd": usd, "cold_share": sum(cold.values()) / len(reqs), "models_per_instance": cap_per_instance,
            "cold_by_tenant": cold}


def dedicated(t, vols):
    return {"usd": len(vols) * t.unit(SM, "USE1-AsyncInf:ml.c7i.xlarge") * lt.HOURS}


# Inference components reserve resources per copy. m7i.xlarge: 4 vCPU, 16 GiB; keep ~1 GiB for the host.
INSTANCE_RES = {"ml.m7i.xlarge": (4.0, 15_000), "ml.c7i.xlarge": (4.0, 7_000)}
IC_PER_COPY = (0.25, 256)          # cores, MiB for one small GBM + server worker [ILLUSTRATIVE]


def instances_for(copies, instance, per_copy=IC_PER_COPY):
    cores, mem = INSTANCE_RES[instance]
    by_cores, by_mem = copies * per_copy[0] / cores, copies * per_copy[1] / mem
    return max(1, -(-max(by_cores, by_mem) // 1)), ("cores" if by_cores >= by_mem else "memory")


def all_ic(t, vols, instance="ml.m7i.xlarge"):
    n, binding = instances_for(len(vols), instance)
    n = int(n)
    return {"usd": n * t.unit(SM, f"USE1-Host:{instance}") * lt.HOURS, "instances": n, "binding": binding}


def ic_attribution(endpoint_usd, capacity, components):
    """Formula 32.1. capacity = (cores, MiB) of the whole endpoint; components = {name: (copies, cores, MiB, hours)}.
    weight_i = copies_i x hours_i x max(cores_i / cores, MiB_i / MiB) / HOURS; idle goes to the platform."""
    cores, mem = capacity
    share = {n: endpoint_usd * c * h * max(k / cores, m / mem) / lt.HOURS for n, (c, k, m, h) in components.items()}
    share["platform idle"] = endpoint_usd - sum(share.values())
    return share


def tiered(t, vols):
    """ICs for CompanyB, CompanyC and CompanyD on 2 x m7i.xlarge (warm, isolated scaling); MME 2 x c7i.xlarge for the tail."""
    named = [k for k in NAMED]
    ic = 2 * t.unit(SM, "USE1-Host:ml.m7i.xlarge") * lt.HOURS
    rest = {k: v for k, v in vols.items() if k not in named}
    m = mme(t, rest, "ml.c7i.xlarge")
    return {"usd": ic + m["usd"], "ic_usd": ic, "mme_usd": m["usd"], "cold_per_day": sum(m["cold_by_tenant"].values())}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t, vols = Tiers(BATCH5), tenants()
    d, ic = dedicated(t, vols), all_ic(t, vols)
    m1, m2 = mme(t, vols, "ml.c7i.xlarge"), mme(t, vols, "ml.m7i.xlarge")
    tr = tiered(t, vols)
    res = {"dedicated": d["usd"], "all_ic": ic["usd"], "mme_c7i": m1["usd"], "mme_m7i": m2["usd"], "tiered": tr["usd"],
           "mme_m7i_cold_per_day": sum(m2["cold_by_tenant"].values()), "mme_m7i_companyb_cold": m2["cold_by_tenant"]["t-companyb"],
           "mme_c7i_cold_per_day": sum(m1["cold_by_tenant"].values()), "tiered_cold_per_day": tr["cold_per_day"],
           "all_ic_instances": ic["instances"], "all_ic_binding": ic["binding"]}
    if a.json:
        print(json.dumps(res, indent=2))
        return res
    print(f"{len(vols)} tenant GL models of {MODEL_MB} MB; SageMaker AI us-east-1 2026-12-10. Sizes [ILLUSTRATIVE].\n")
    rows = [("A dedicated async endpoint per tenant", d["usd"], "no cold loads; 415 endpoints to run"),
            (f"B one IC per tenant, {ic['instances']} x ml.m7i.xlarge", ic["usd"], f"bound by {ic['binding']}; no cold loads"),
            ("C MME 2 x ml.c7i.xlarge", m1["usd"], f"{res['mme_c7i_cold_per_day']:,} cold loads/day"),
            ("D MME 2 x ml.m7i.xlarge", m2["usd"], f"{res['mme_m7i_cold_per_day']:,} cold loads/day, CompanyB {res['mme_m7i_companyb_cold']}"),
            ("E ICs for named tenants + MME 2 x c7i for tail", tr["usd"], f"{tr['cold_per_day']:,} cold loads/day")]
    for name, usd, note in rows:
        print(f"  {name:<48}${usd:>10,.0f}/month  {note}")
    return res


if __name__ == "__main__":
    main()
