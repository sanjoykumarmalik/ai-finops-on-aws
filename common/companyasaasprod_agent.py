"""CompanyASaaSProd's exception-resolution agent: shared profile for Chapters 41 to 43.

Exceptions are raised by validation (Chapter 4) and arrive already classified by rule. Each category has a fixed
workflow (Step Functions + Lambda tools, one optional model call) and an agent alternative (Claude Haiku 4.5 on
AgentCore Runtime with ERP tools behind AgentCore Gateway). Every value is [ILLUSTRATIVE]: rates come from
CompanyASaaSProd's November shadow run, in which both paths processed the same 6,000 exceptions.
"""
import math
import random

MONTHLY = 54_000
HUMAN_COST = 12.0        # AP specialist time to resolve one exception by hand (Chapter 4)
WRONG_COST = 60.0        # an exception resolved wrongly: reversal, supplier contact, re-post (Chapter 22)

# share: of monthly exceptions
# wf_resolve / wf_wrong: fixed workflow resolves (correctly) / resolves wrongly, share of attempts
# wf_steps: state transitions; wf_llm: model calls (Haiku 4.5, 2,000 in / 300 out) per run
# ag_resolve / ag_wrong: agent; ag_steps: mean model turns (lognormal, sigma 0.6)
# ag_on_residual: agent resolve rate on exceptions the workflow already failed (harder cases)
CATEGORIES = {
    "duplicate":       dict(share=0.22, wf_resolve=0.95, wf_wrong=0.005, wf_steps=10, wf_llm=0,
                            ag_resolve=0.96, ag_wrong=0.020, ag_steps=4, ag_on_residual=0.40),
    "price_variance":  dict(share=0.24, wf_resolve=0.88, wf_wrong=0.005, wf_steps=14, wf_llm=0,
                            ag_resolve=0.93, ag_wrong=0.020, ag_steps=6, ag_on_residual=0.45),
    "missing_po":      dict(share=0.18, wf_resolve=0.35, wf_wrong=0.005, wf_steps=18, wf_llm=1,
                            ag_resolve=0.72, ag_wrong=0.025, ag_steps=11, ag_on_residual=0.60),
    "tax_coding":      dict(share=0.14, wf_resolve=0.40, wf_wrong=0.010, wf_steps=16, wf_llm=1,
                            ag_resolve=0.70, ag_wrong=0.025, ag_steps=9, ag_on_residual=0.55),
    "vendor_master":   dict(share=0.12, wf_resolve=0.00, wf_wrong=0.000, wf_steps=4, wf_llm=0,
                            ag_resolve=0.00, ag_wrong=0.000, ag_steps=3, ag_on_residual=0.0,
                            human_only=True),     # bank-detail changes: segregation-of-duties control
    "other":           dict(share=0.10, wf_resolve=0.05, wf_wrong=0.005, wf_steps=6, wf_llm=1,
                            ag_resolve=0.55, ag_wrong=0.030, ag_steps=16, ag_on_residual=0.52),
}

# One model turn (Formula 41.1): a cached prefix (system prompt + 14 tool schemas), the exception payload, and the
# conversation so far, which grows by one tool result and one model turn per step.
STEP = {"prefix_tokens": 4_600, "payload_tokens": 1_200, "tool_result_tokens": 600, "output_tokens": 250,
        "llm_seconds": 2.8, "tool_seconds": 0.9, "cpu_active_share": 0.10, "vcpus": 1.0, "memory_gb": 1.5,
        "stm_events_per_step": 2, "span_kb_per_step": 31, "lambda_gb_s_per_tool": 0.2}
SESSION = {"ltm_retrievals": 1, "ltm_records_written": 0.3, "ltm_retention_months": 12,
           "idle_timeout_s": 900, "v2_reclaim_s": 120, "min_memory_gb": 0.128}
SIGMA = 0.6
MAX_STEPS_TODAY = 40     # the framework's default iteration limit; Chapter 42 sets a real one


def step_samples(mean, n=20_000, seed=41, sigma=SIGMA, cap=MAX_STEPS_TODAY):
    """Heavy-tailed step counts with the given mean (lognormal, rounded, at least 1, capped)."""
    rng = random.Random(seed)
    mu = math.log(mean) - sigma ** 2 / 2
    return [min(cap, max(1, round(rng.lognormvariate(mu, sigma)))) for _ in range(n)]
