import csv
import pathlib
import shutil
import subprocess

import boto3
import pytest
from botocore.stub import Stubber

import worksheet as ws
import worksheet_inputs as wi
import sqltest

HERE = pathlib.Path(__file__).resolve().parent


def test_worksheet_matches_chapters():
    rows, s = ws.compute()
    import sys
    sys.path.insert(0, str(HERE.parent / "ch50-chargeback"))
    import pricing
    assert s["COGS"] == pytest.approx(sum(v["total"] for v in pricing.cogs().values()), abs=2)   # Chapter 50
    assert rows["agent"]["CPSO"] == pytest.approx(4.04, abs=0.005)                               # Chapter 41
    assert rows["assistant"]["model"] / rows["assistant"]["successes"] * 1000 == pytest.approx(2.13, abs=0.01)
    assert s["gross margin"] == pytest.approx(0.727, abs=0.001)


def test_overrides():
    rows, _ = ws.compute({"escape_rate": 0.0034})
    assert rows["extraction"]["rework"] == pytest.approx(2 * 61_200)
    rows, _ = ws.compute({"extraction_successes": 1_150_000})
    assert rows["extraction"]["successes"] == 1_150_000


def test_formula_index():
    rows = list(csv.DictReader(open(HERE / "formulas.csv")))
    nums = [r["formula"] for r in rows]
    assert len(nums) == len(set(nums)) >= 95
    assert {"1.1", "3.5", "12.7", "47.1", "50.1", "53.1"} <= set(nums)
    assert all(r["definition"] for r in rows)


def test_xlsx_recalculates_to_python(tmp_path):
    path = ws.build_xlsx(tmp_path / "w.xlsx")
    soffice = shutil.which("soffice")
    if not soffice:
        pytest.skip("LibreOffice not installed: formulas not recalculated")
    out = tmp_path / "out"
    subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(out), str(path)],
                   check=True, capture_output=True, timeout=180)
    from openpyxl import load_workbook
    w = load_workbook(out / "w.xlsx", data_only=True)["Worksheet"]
    rows, s = ws.compute()
    assert w["J2"].value == pytest.approx(rows["extraction"]["CPSO"])
    assert w["J4"].value == pytest.approx(rows["agent"]["CPSO"])
    assert w["H7"].value == pytest.approx(s["gross margin"])


def test_query_54_1():
    con = sqltest.companyasaasprod_db(scale=0.002)
    con.execute("CREATE TABLE l54 AS SELECT * FROM (VALUES ('extraction', TIMESTAMP '2026-11-03 10:00:00', 20.5),"
                "('extraction', TIMESTAMP '2026-12-01 00:00:00', 99.0), (NULL, TIMESTAMP '2026-11-04 10:00:00', 0.4),"
                "('assistant', TIMESTAMP '2026-11-05 10:00:00', 0.3)) v(feature, cell_time, ledger_cost)")
    df = sqltest.run(con, HERE / "sql/54-01-worksheet-inputs.sql", ledger_table="l54", outcomes_table="outcomes",
                     month_start="2026-11-01").set_index("feature")
    assert df.loc["extraction", "model_cost"] == pytest.approx(20.5)
    assert df.loc["unattributed", "model_cost"] == pytest.approx(0.4)
    assert df.loc["extraction", "successes"] > 0 and df.loc["assistant", "successes"] == 0


def test_inputs_from_athena(tmp_path):
    ath = boto3.client("athena", region_name="us-east-1")
    with Stubber(ath) as s:
        s.add_response("start_query_execution", {"QueryExecutionId": "q"})
        s.add_response("get_query_execution", {"QueryExecution": {"Status": {"State": "SUCCEEDED"}}})
        s.add_response("get_query_results", {"ResultSet": {"Rows": [
            {"Data": [{"VarCharValue": c} for c in ("feature", "model_cost", "successes")]},
            {"Data": [{"VarCharValue": c} for c in ("agent", "1702.10", "53880")]},
            {"Data": [{"VarCharValue": c} for c in ("extraction", "22410.55", "1196002")]}]}})
        ov = wi.from_athena(ath, "SELECT 1", "finops", tmp_path / "in.yaml", sleep=lambda s: None)
    assert ov == {"agent_ai": 1702.10, "exceptions_resolved": 53880, "extraction_model": 22410.55,
                  "extraction_successes": 1196002}
    assert "extraction_model: 22410.55" in (tmp_path / "in.yaml").read_text()
