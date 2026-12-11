"""Helpers to run the book's Athena (Trino) SQL on DuckDB in offline tests.

Only two dialect translations are applied, both documented in Chapter 7:
  element_at(map, 'k')  ->  map['k']     (Athena returns value-or-NULL; DuckDB's element_at returns a list)
  from_iso8601_timestamp(x) -> CAST(x AS TIMESTAMP)
Anything else that differs between engines is a bug in the book's SQL.
"""
import pathlib
import re

import duckdb

import synthetic_companyasaasprod


def render(path, **params):
    sql = pathlib.Path(path).read_text()
    for k, v in params.items():
        sql = sql.replace("${" + k + "}", v)
    sql = re.sub(r"element_at\((\w+),\s*('[^']+')\)", r"\1[\2]", sql)
    sql = re.sub(r"from_iso8601_timestamp\(([^)]+)\)", r"CAST(\1 AS TIMESTAMP)", sql)
    return sql


def companyasaasprod_db(scale=0.002, seed=7):
    con = duckdb.connect()
    synthetic_companyasaasprod.load_duckdb(con, scale=scale, seed=seed)
    return con


def run(con, path, **params):
    params.setdefault("cur_table", "cur")
    params.setdefault("period", "2026-11")
    return con.execute(render(path, **params)).fetchdf()


def run_ddl(con, path, **params):
    """Execute a statement that returns no rows (CREATE VIEW ...)."""
    params.setdefault("cur_table", "cur")
    params.setdefault("period", "2026-11")
    con.execute(render(path, **params))
