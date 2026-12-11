#!/usr/bin/env python3
"""Run Queries 13.1 to 13.3 on simulated CompanyASaaSProd data with DuckDB.
Status: [TESTED-OFFLINE]. Output is [SIMULATED OUTPUT] at scale 0.01 (default);
multiply costs by 100 for full CompanyASaaSProd volume.
"""
import argparse
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "common"), str(HERE)]
import sqltest  # noqa: E402
import ch13_data  # noqa: E402


def build(scale=0.01):
    con = sqltest.companyasaasprod_db(scale=scale)
    ch13_data.add_columns(con)
    ch13_data.insert_eks_rows(con, scale=scale)
    ch13_data.apply_cost_categories(con)
    return con


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=float, default=0.01)
    a = ap.parse_args(argv)
    con = build(a.scale)
    for q in ("13-01-eks-split-by-namespace", "13-02-split-check", "13-03-cost-pool-with-split-charge"):
        print(f"Query {int(q[:2])}.{int(q[3:5])} [SIMULATED OUTPUT]")
        print(sqltest.run(con, HERE / "sql" / f"{q}.sql").to_string(index=False), "\n")


if __name__ == "__main__":
    main()
