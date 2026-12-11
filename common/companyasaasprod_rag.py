"""CompanyASaaSProd's policy assistant (RAG) and exception agent: shared profiles for Chapters 38 to 43.

Corpus and query volumes follow Chapter 16; request sizes follow Chapters 24 and 30; agent volumes follow
Chapter 4. Every value is [ILLUSTRATIVE] unless a chapter measures it.
"""
CORPUS = {
    "documents": 60_000, "tokens_per_doc": 3_000, "chunk_tokens": 512, "overlap": 0.15,
    "chunks": 420_000, "dims": 1024, "metadata_bytes": 300, "key_bytes": 36,
    "monthly_change": 0.03, "raw_gb": 18.0,          # source files (PDF, DOCX) as stored: ~300 KB each
    "tenants": 415,
}

ASSISTANT = {
    "questions": 180_000, "question_tokens": 40, "system_tokens": 450,
    "top_k_retrieved": 20, "top_k_context": 5, "context_tokens_per_chunk": 512,
    "answer_tokens": 300, "answered_share": 0.86,     # judged correct and grounded (Chapter 43 sampling)
    "peak_factor": 3.3, "business_share": 0.80,       # share of questions in weekday business hours
}


def context_tokens(k=None, chunk=None):
    k = ASSISTANT["top_k_context"] if k is None else k
    chunk = ASSISTANT["context_tokens_per_chunk"] if chunk is None else chunk
    return k * chunk


def prompt_tokens(k=None, chunk=None):
    """Input tokens of one generation call: system + question + retrieved context (about 3,000 at k=5)."""
    return ASSISTANT["system_tokens"] + ASSISTANT["question_tokens"] + context_tokens(k, chunk)


EXCEPTIONS = {
    # Chapter 4: 54,000 exceptions a month raised by validation (price, PO, vendor, duplicate, tax ...).
    "monthly": 54_000,
    "human_cost_usd": 12.0,          # AP specialist time to resolve one exception by hand
}
