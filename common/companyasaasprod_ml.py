"""CompanyASaaSProd's self-hosted models and their measured shapes. Chapters 31 to 37.

Model latencies, sizes and per-instance throughputs are [ILLUSTRATIVE] stand-ins for the load tests
in Chapter 34 (replace them with your own). Volumes follow Chapters 4, 13, 14 and 20.
"""
SERVICES = {
    # GL account suggestion: gradient-boosted classifier, one request per invoice (about 4 lines).
    "gl-classifier": {"requests": 1_200_000, "kind": "cpu", "model_mb": 150, "payload_kb_in": 6, "payload_kb_out": 1,
                      "latency_ms": {"ml.c7i.xlarge": 12, "ml.m7i.xlarge": 12, "ml.g6.xlarge": 14, "serverless-2GB": 40},
                      "slo_ms": 2000, "feature": "extraction",
                      "today": {"option": "real-time", "instance": "ml.g6.xlarge", "count": 2}},
    # Cross-encoder reranker for the policy assistant: 20 passages per question, interactive.
    "reranker": {"requests": 180_000, "kind": "gpu", "model_mb": 1100, "payload_kb_in": 40, "payload_kb_out": 1,
                 "latency_ms": {"ml.g6.xlarge": 45, "ml.g5.xlarge": 50, "ml.inf2.xlarge": 38, "ml.c7i.xlarge": 900,
                                "serverless-6GB": 1800},
                 "slo_ms": 300, "feature": "assistant",
                 "today": {"option": "eks-pod", "instance": "g6.12xlarge (1 of 4 GPUs)", "count": 1}},
}
