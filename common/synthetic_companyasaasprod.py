"""Synthetic CompanyASaaSProd data for offline labs: CUR 2.0 rows, Bedrock invocation
log records, and outcome events that are mutually consistent.

Used by the offline tests and demos in Chapters 7, 9, 10, 12, 13 and 45.

EVERYTHING this module produces is [SIMULATED]. Prices come from the
2026-12-10 snapshot; volumes and quality rates come from
common/companyasaasprod_assumptions.yaml. Column names follow the CUR 2.0 data
dictionary and the Bedrock invocation-log schema as documented on 2026-12-10.
Product-code and usage-type values for AWS Marketplace models are modeled on
the Price List and on publicly reported CUR rows; check yours with Query 5.1.

Grain: one CUR row per (day, resource, principal/tags, token kind). Real CUR
2.0 hourly exports have 24x more rows; the ledger logic is grain-independent.
"""
import datetime as dt
import pathlib
import random
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from pricing_lookup import PriceBook  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
AI_ACCOUNT = "222233334444"
APP_ACCOUNT = "111122223333"
CALLER = f"arn:aws:sts::{AI_ACCOUNT}:assumed-role/companyasaasprod-bedrock-caller"
SYSTEM_PROFILE_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
SYSTEM_PROFILE_ARN = f"arn:aws:bedrock:us-east-1:{AI_ACCOUNT}:inference-profile/{SYSTEM_PROFILE_ID}"
COMPANYB_AIP_ARN = f"arn:aws:bedrock:us-east-1:{AI_ACCOUNT}:application-inference-profile/k8x2examplep"
NOVA_LITE_ID = "us.amazon.nova-lite-v1:0"
NOVA_LITE_ARN = f"arn:aws:bedrock:us-east-1:{AI_ACCOUNT}:inference-profile/{NOVA_LITE_ID}"
GL_ENDPOINT_ARN = f"arn:aws:sagemaker:us-east-1:{AI_ACCOUNT}:endpoint/companyasaasprod-gl-classifier"

# Questions per invoice for the policy assistant (CompanyC asks far more)
QUESTIONS_PER_INVOICE = {"t-companyb": 0.08, "t-companyc": 0.40, "t-companyd": 0.12, "t-longtail": 0.10}
ASSISTANT_TOKENS = {"input": 3200, "output": 350}
LOG_LOSS_RATE = 0.004  # share of calls whose invocation log record never arrives


def _load():
    cfg = yaml.safe_load(open(ROOT / "common/companyasaasprod_assumptions.yaml"))
    prices = PriceBook(cfg["meta"]["pricing_snapshot"])
    return cfg, prices


def _ts(day, hour=0, minute=0, second=0):
    return dt.datetime(day.year, day.month, day.day, hour, minute, second)


def generate(period="2026-11", scale=0.002, seed=7):
    """Return (cur_rows, invocation_logs, outcome_events).

    scale multiplies every volume so tests stay small; bill and telemetry are
    generated from the same simulated requests, so they reconcile except for
    LOG_LOSS_RATE and the non-token line items.
    """
    cfg, prices = _load()
    rnd = random.Random(seed)
    ex = cfg["extraction"]
    haiku = ex["candidates"]["claude-haiku-4-5"]
    p_in = prices.per_unit_ref(haiku["price_input"])
    p_out = prices.per_unit_ref(haiku["price_output"])
    nl_in = prices.per_unit("AmazonBedrock", "USE1-NovaLite-input-tokens", "Nova Lite")
    nl_out = prices.per_unit("AmazonBedrock", "USE1-NovaLite-output-tokens", "Nova Lite")
    g6 = prices.per_unit("AmazonSageMaker", "USE1-Host:ml.g6.xlarge", "Amazon SageMaker")

    year, month = map(int, period.split("-"))
    days = [dt.date(year, month, d) for d in range(1, 31)]
    plan_of = {t["id"]: t["plan"] for t in cfg["tenants"]}

    logs, outcomes = [], []
    # bill accumulators: key -> [tokens]
    bill_tokens = {}

    def add_bill(day, resource_arn, plan, feature, tenant_tag, model, kind, tokens):
        k = (day, resource_arn, plan, feature, tenant_tag, model, kind)
        bill_tokens[k] = bill_tokens.get(k, 0) + tokens

    req = 0
    for day in days:
        for t in cfg["tenants"]:
            tid, plan = t["id"], t["plan"]
            n = max(1, round(t["invoices_per_month"] / 30 * scale * rnd.uniform(0.9, 1.1)))
            on_aip = tid == "t-companyb"
            res_arn = COMPANYB_AIP_ARN if on_aip else SYSTEM_PROFILE_ARN
            model_ref = COMPANYB_AIP_ARN if on_aip else SYSTEM_PROFILE_ID
            tenant_tag = "t-companyb" if on_aip else None
            for i in range(n):
                req += 1
                trace = f"1-{day:%Y%m%d}-{tid}-{i:06d}"
                hour = rnd.randrange(24)
                attempts = 1
                first_ok = rnd.random() < haiku["first_pass"]
                if not first_ok:
                    attempts = 2
                for a in range(attempts):
                    tin = round((ex["input_tokens"] + (ex["retry_extra_input_tokens"] if a else 0)) * rnd.uniform(0.85, 1.15))
                    tout = round(ex["output_tokens"] * rnd.uniform(0.8, 1.2))
                    add_bill(day, res_arn, plan, "extraction", tenant_tag, "Claude Haiku 4.5", "input", tin)
                    add_bill(day, res_arn, plan, "extraction", tenant_tag, "Claude Haiku 4.5", "output", tout)
                    if rnd.random() >= LOG_LOSS_RATE:
                        logs.append({
                            "timestamp": _ts(day, hour, rnd.randrange(60), a).strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "accountId": AI_ACCOUNT, "region": "us-east-1",
                            "requestId": f"req-{req:08d}-{a}", "operation": "Converse",
                            "modelId": model_ref,
                            "identity": {"arn": f"{CALLER}/companyasaasprod-extraction-{plan}"},
                            "requestMetadata": {"app": "companyasaasprod", "tenant_id": tid, "plan": plan,
                                                "feature": "extraction", "outcome_type": "invoice_posted",
                                                "trace_id": trace},
                            "input": {"inputTokenCount": tin}, "output": {"outputTokenCount": tout},
                        })
                if first_ok:
                    status = "Succeeded"
                elif rnd.random() < haiku["retry_pass"]:
                    status = "Succeeded"
                else:
                    status = "HumanReviewed" if rnd.random() < cfg["human_review"]["within_sla_share"] else "Failed"
                outcomes.append({"date": day.isoformat(), "tenant_id": tid, "plan": plan, "trace_id": trace,
                                 "outcome_type": "invoice_posted", "status": status, "attempts": attempts})
            # policy assistant questions on Nova Lite (shared system profile)
            q = max(0, round(n * QUESTIONS_PER_INVOICE[tid] * rnd.uniform(0.8, 1.2)))
            for j in range(q):
                req += 1
                tin = round(ASSISTANT_TOKENS["input"] * rnd.uniform(0.7, 1.3))
                tout = round(ASSISTANT_TOKENS["output"] * rnd.uniform(0.6, 1.4))
                add_bill(day, NOVA_LITE_ARN, plan, "assistant", None, "Nova Lite", "input", tin)
                add_bill(day, NOVA_LITE_ARN, plan, "assistant", None, "Nova Lite", "output", tout)
                if rnd.random() >= LOG_LOSS_RATE:
                    logs.append({
                        "timestamp": _ts(day, rnd.randrange(24)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "accountId": AI_ACCOUNT, "region": "us-east-1", "requestId": f"req-{req:08d}",
                        "operation": "Converse", "modelId": NOVA_LITE_ID,
                        "identity": {"arn": f"{CALLER}/companyasaasprod-assistant-{plan}"},
                        "requestMetadata": {"app": "companyasaasprod", "tenant_id": tid, "plan": plan,
                                            "feature": "assistant", "outcome_type": "policy_question_answered",
                                            "trace_id": f"1-{day:%Y%m%d}-{tid}-q{j:05d}"},
                        "input": {"inputTokenCount": tin}, "output": {"outputTokenCount": tout},
                    })

    cur = []

    def row(**kw):
        base = {
            "billing_period": period, "bill_payer_account_id": APP_ACCOUNT,
            "line_item_usage_account_id": AI_ACCOUNT, "line_item_usage_account_name": "companyasaasprod-prod-ai",
            "line_item_line_item_type": "Usage", "line_item_operation": "",
            "line_item_resource_id": "", "line_item_iam_principal": None,
            "line_item_line_item_description": "", "product_product_family": "",
            "product_region_code": "us-east-1", "tags": {"accountTag/env": "prod"}, "product": {},
            "pricing_public_on_demand_cost": None,
        }
        base.update(kw)
        if base["pricing_public_on_demand_cost"] is None:
            base["pricing_public_on_demand_cost"] = base["line_item_unblended_cost"]
        cur.append(base)

    for (day, res, plan, feature, tenant_tag, model, kind), tokens in sorted(bill_tokens.items(), key=lambda kv: str(kv[0])):
        tags = {"accountTag/env": "prod", "iamPrincipal/plan": plan, "iamPrincipal/feature": feature}
        if tenant_tag:
            tags.update({"resourceTags/tenant": tenant_tag, "resourceTags/feature": feature,
                         "resourceTags/app": "companyasaasprod", "resourceTags/plan": plan})
        if model == "Claude Haiku 4.5":
            ut = f"USE1-MP:USE1_{'InputTokenCount' if kind == 'input' else 'OutputTokenCount'}-Units"
            unit, amount = "1M tokens", tokens / 1e6
            cost = tokens * (p_in if kind == "input" else p_out)
            code, provider = "AmazonBedrockFoundationModels", "Anthropic"
        else:
            ut = f"USE1-NovaLite-{kind}-tokens"
            unit, amount = "1K tokens", tokens / 1e3
            cost = tokens * (nl_in if kind == "input" else nl_out)
            code, provider = "AmazonBedrock", "Amazon"
        row(line_item_usage_start_date=_ts(day), line_item_product_code=code, product_servicecode=code,
            product_product_family="Amazon Bedrock", line_item_usage_type=ut,
            line_item_operation="InvokeModelInference", line_item_resource_id=res,
            line_item_iam_principal=f"{CALLER}/companyasaasprod-{feature}-{plan}",
            line_item_usage_amount=amount, pricing_unit=unit, line_item_unblended_cost=cost,
            tags=tags, product={"provider": provider, "model": model,
                                "inference_type": f"{kind} tokens", "feature": "On-Demand"})

    for day in days:
        row(line_item_usage_start_date=_ts(day), line_item_product_code="AmazonSageMaker",
            product_servicecode="AmazonSageMaker", line_item_usage_type="USE1-Host:ml.g6.xlarge",
            line_item_operation="RunInstance:0001", line_item_resource_id=GL_ENDPOINT_ARN,
            line_item_usage_amount=48 * scale, pricing_unit="Hrs", line_item_unblended_cost=48 * scale * g6,
            tags={"accountTag/env": "prod", "resourceTags/feature": "extraction",
                  "resourceTags/app": "companyasaasprod", "resourceTags/cost-pool": "direct-compute"})
        inv = sum(t["invoices_per_month"] for t in cfg["tenants"]) / 30 * scale
        row(line_item_usage_start_date=_ts(day), line_item_product_code="AmazonTextract",
            product_servicecode="AmazonTextract", line_item_usage_type="USE1-PagesProcessed",
            line_item_usage_amount=inv * 2.2, pricing_unit="Pages",
            line_item_unblended_cost=inv * cfg["non_model_costs_per_invoice"]["document_processing"],
            line_item_usage_account_id=APP_ACCOUNT, line_item_usage_account_name="companyasaasprod-prod-app",
            tags={"accountTag/env": "prod"})  # untagged on purpose: Chapter 9 finds it
        row(line_item_usage_start_date=_ts(day), line_item_product_code="AmazonCloudWatch",
            product_servicecode="AmazonCloudWatch", line_item_usage_type="USE1-DataProcessing-Bytes",
            line_item_resource_id=f"arn:aws:logs:us-east-1:{AI_ACCOUNT}:log-group:/companyasaasprod/bedrock/invocations",
            line_item_usage_amount=0.28 * scale * 1000 / 1000, pricing_unit="GB",
            line_item_unblended_cost=0.28 * scale * 0.5,
            tags={"accountTag/env": "prod", "resourceTags/feature": "platform-observability",
                  "resourceTags/cost-pool": "shared-platform", "resourceTags/app": "companyasaasprod"})
        row(line_item_usage_start_date=_ts(day), line_item_product_code="AmazonECS",
            product_servicecode="AmazonECS", line_item_usage_type="USE1-Fargate-vCPU-Hours:perCPU",
            line_item_resource_id=f"arn:aws:ecs:us-east-1:{AI_ACCOUNT}:service/ai/gateway",
            line_item_usage_amount=96 * scale, pricing_unit="hours",
            line_item_unblended_cost=20.67 * scale,
            tags={"accountTag/env": "prod", "resourceTags/feature": "shared-gateway",
                  "resourceTags/cost-pool": "shared-platform", "resourceTags/app": "companyasaasprod"})
    row(line_item_usage_start_date=_ts(days[0]), line_item_product_code="AmazonBedrock",
        product_servicecode="AmazonBedrock", line_item_line_item_type="Credit",
        line_item_usage_type="", line_item_usage_amount=0, pricing_unit="",
        line_item_unblended_cost=-500 * scale, pricing_public_on_demand_cost=0.0,
        product_product_family="Amazon Bedrock")
    return cur, logs, outcomes


CUR_DDL = """CREATE TABLE cur (
  billing_period VARCHAR, bill_payer_account_id VARCHAR, line_item_usage_account_id VARCHAR,
  line_item_usage_account_name VARCHAR, line_item_line_item_type VARCHAR,
  line_item_usage_start_date TIMESTAMP, line_item_product_code VARCHAR, product_servicecode VARCHAR,
  product_product_family VARCHAR, product_region_code VARCHAR, line_item_usage_type VARCHAR,
  line_item_operation VARCHAR, line_item_resource_id VARCHAR, line_item_iam_principal VARCHAR,
  line_item_line_item_description VARCHAR, line_item_usage_amount DOUBLE, pricing_unit VARCHAR,
  line_item_unblended_cost DOUBLE, pricing_public_on_demand_cost DOUBLE,
  tags MAP(VARCHAR, VARCHAR), product MAP(VARCHAR, VARCHAR))"""

CUR_COLS = ["billing_period", "bill_payer_account_id", "line_item_usage_account_id",
            "line_item_usage_account_name", "line_item_line_item_type", "line_item_usage_start_date",
            "line_item_product_code", "product_servicecode", "product_product_family", "product_region_code",
            "line_item_usage_type", "line_item_operation", "line_item_resource_id", "line_item_iam_principal",
            "line_item_line_item_description", "line_item_usage_amount", "pricing_unit",
            "line_item_unblended_cost", "pricing_public_on_demand_cost", "tags", "product"]


def load_duckdb(con, scale=0.002, seed=7, period="2026-11"):
    """Create tables cur, bedrock_invocations_v and outcomes in a DuckDB connection."""
    cur, logs, outcomes = generate(period=period, scale=scale, seed=seed)
    con.execute(CUR_DDL)
    con.executemany(f"INSERT INTO cur VALUES ({','.join('?' * len(CUR_COLS))})",
                    [[r.get(c) for c in CUR_COLS] for r in cur])
    # The typed view that Chapter 12's Athena DDL creates over raw invocation logs
    con.execute("""CREATE TABLE bedrock_invocations_v (event_time TIMESTAMP, model_ref VARCHAR,
        principal_arn VARCHAR, tenant_id VARCHAR, plan VARCHAR, feature VARCHAR, trace_id VARCHAR,
        input_tokens BIGINT, output_tokens BIGINT, request_id VARCHAR,
        cache_read_tokens BIGINT DEFAULT 0, cache_write_tokens BIGINT DEFAULT 0)""")
    import pandas as pd
    logs_df = pd.DataFrame([{
        "event_time": dt.datetime.strptime(r["timestamp"], "%Y-%m-%dT%H:%M:%SZ"), "model_ref": r["modelId"],
        "principal_arn": r["identity"]["arn"], "tenant_id": r["requestMetadata"]["tenant_id"],
        "plan": r["requestMetadata"]["plan"], "feature": r["requestMetadata"]["feature"],
        "trace_id": r["requestMetadata"]["trace_id"], "input_tokens": r["input"]["inputTokenCount"],
        "output_tokens": r["output"]["outputTokenCount"], "request_id": r["requestId"]} for r in logs])
    con.register("logs_df", logs_df)
    con.execute("""INSERT INTO bedrock_invocations_v (event_time, model_ref, principal_arn, tenant_id, plan,
        feature, trace_id, input_tokens, output_tokens, request_id) SELECT * FROM logs_df""")
    con.unregister("logs_df")
    con.execute("""CREATE TABLE outcomes (event_date DATE, tenant_id VARCHAR, plan VARCHAR, trace_id VARCHAR,
        outcome_type VARCHAR, status VARCHAR, attempts INTEGER)""")
    out_df = pd.DataFrame(outcomes)[["date", "tenant_id", "plan", "trace_id", "outcome_type", "status", "attempts"]]
    con.register("out_df", out_df)
    con.execute("INSERT INTO outcomes SELECT CAST(date AS DATE), tenant_id, plan, trace_id, outcome_type, status, attempts FROM out_df")
    con.unregister("out_df")
    return len(cur), len(logs), len(outcomes)


if __name__ == "__main__":
    c, l, o = (len(x) for x in generate())
    print(f"cur rows={c} invocation logs={l} outcome events={o}")
