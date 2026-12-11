"""CompanyASaaSProd's shared platform and its usage drivers: shared profile for Chapters 44 to 52.

The shared platform is everything the three AI features use together: the AI gateway (Fargate tasks behind an
Application Load Balancer, in private subnets, with interface VPC endpoints and NAT gateways), observability
(invocation logs, metrics, alarms), the idle share of the shared GPU nodes (Chapter 13), evaluation (Chapter 43)
and the cost ledger itself (Chapter 12). Resource counts and driver volumes are [ILLUSTRATIVE], from
CompanyASaaSProd's November 2026 month after the Chapter 38 to 43 changes; prices come from the snapshots.
"""
FEATURES = ("extraction", "assistant", "agent")
TENANTS = ("t-companyb", "t-companyc", "t-companyd", "t-longtail")

RESOURCES = {
    "gateway_tasks": {"count": 4, "vcpu": 1, "gb": 2, "arch": "ARM"},       # Fargate, always on
    "alb": {"count": 1, "avg_lcu": 2.0},
    "endpoints": {"services": ["bedrock-runtime", "bedrock-agent-runtime", "bedrock-agentcore", "logs", "sts",
                               "ecr.api", "ecr.dkr", "secretsmanager"], "azs": 3},
    "nat": {"count": 3},                                                     # one per AZ; ERP APIs are on the internet
    "log_retention_months": 3,
    "metrics": 420, "alarms": 60,
    "gpu_idle_usd": 299.0,           # Chapter 35 policy P2 node cost x 30% unused (split cost allocation, Chapter 13)
    "ledger_usd": 25.0,              # Athena scans and Glue for the Chapter 12 ledger
}

# Monthly driver volumes per feature
DRIVERS = {
    "gateway_requests": {"extraction": 1_560_000, "assistant": 360_000, "agent": 172_000},
    "gateway_gb": {"extraction": 41.0, "assistant": 2.3, "agent": 4.9},         # prompts + responses on the wire
    "erp_gb": {"extraction": 6.0, "assistant": 0.0, "agent": 3.5},              # ERP API calls through NAT
    "log_gb": {"extraction": 45.0, "assistant": 2.5, "agent": 5.3},              # invocation logs with bodies
    "metrics": {"extraction": 210, "assistant": 90, "agent": 120},
    "gpu_requested_hours": {"extraction": 2 * 730 * 2 / 3, "assistant": 2 * 730 / 3, "agent": 0.0},
    "evaluation_usd": {"extraction": 0.0, "assistant": 245.0, "agent": 289.0},  # Chapter 43, tagged per target
}

# Direct (attributed) monthly cost per feature after Chapters 38 to 43 [ILLUSTRATIVE roll-up of Chapters 24 to 43]
DIRECT = {"extraction": 12_400 + 2_538 + 156, "assistant": 330.0, "agent": 1_597.0 + 30.0}

# Tenant shares of each feature's activity (Chapter 12 synthetic data; questions per invoice from Chapter 4)
TENANT_SHARE = {
    "extraction": {"t-companyb": 600 / 1200, "t-companyc": 250 / 1200, "t-companyd": 50 / 1200, "t-longtail": 300 / 1200},
    "assistant": {"t-companyb": 48 / 184, "t-companyc": 100 / 184, "t-companyd": 6 / 184, "t-longtail": 30 / 184},
    "agent": {"t-companyb": 0.45, "t-companyc": 0.25, "t-companyd": 0.05, "t-longtail": 0.25},
}
OUTCOMES = {"extraction": 1_200_000, "assistant": 154_800, "agent": 54_000}
