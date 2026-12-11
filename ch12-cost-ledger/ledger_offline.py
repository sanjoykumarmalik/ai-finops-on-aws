#!/usr/bin/env python3
"""Build the Chapter 12 transaction cost ledger on simulated CompanyASaaSProd data,
offline, with DuckDB. Runs Queries 12.1 to 12.4 exactly as they run on Athena
(apart from the two translations in common/sqltest.py).

Status: [TESTED-OFFLINE]. Output is [SIMULATED OUTPUT] at scale 0.01 (default);
multiply costs by 100 for full CompanyASaaSProd volume.
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "common"))
import sqltest  # noqa: E402

SQL = pathlib.Path(__file__).resolve().parent / "sql"
PARAMS = {"grain": "day", "min_coverage": "0.99"}


def build(con, **params):
    p = {**PARAMS, **params}
    sqltest.run_ddl(con, SQL / "12-01-ledger-cells.sql", **p)
    sqltest.run_ddl(con, SQL / "12-02-cost-ledger.sql", **p)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-coverage", default="0.99")
    ap.add_argument("--scale", type=float, default=0.01)
    a = ap.parse_args(argv)
    con = sqltest.companyasaasprod_db(scale=a.scale)
    p = build(con, min_coverage=a.min_coverage)
    import pandas as pd
    pd.set_option("display.width", 160)
    print("Query 12.3 reconciliation [SIMULATED OUTPUT]")
    print(sqltest.run(con, SQL / "12-03-reconciliation.sql", **p).to_string(index=False))
    print("\nQuery 12.4 model cost per success by tenant [SIMULATED OUTPUT]")
    print(sqltest.run(con, SQL / "12-04-tenant-cpso.sql", **p).to_string(index=False))


if __name__ == "__main__":
    main()
