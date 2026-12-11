"""CompanyASaaSProd request classes and their hourly traffic shape. Chapters 24 to 30.

Volumes follow common/companyasaasprod_assumptions.yaml (1.2M invoices a month) and Chapters 16 to 22.
Token profiles are per request after Chapter 17's cleaning. Every value is [ILLUSTRATIVE].
"""
import math

HOURS = 730

STD_PLAN_INVOICES = 600_000      # CompanyC, CompanyD, long tail (Standard SLA: 4 business hours)
ATTEMPTS = 1.045                 # extraction attempts per invoice, including retries (Chapter 3)


def weekend_share(shape=None):
    """Share of monthly load that arrives on Saturday or Sunday (US Eastern)."""
    shape = shape or hourly_shape()
    return sum(x for h, x in enumerate(shape) if _weekend(h)) / sum(shape)


def _weekend(h):
    return (h // 24) % 7 >= 5


def _classes():
    ws = weekend_share()
    return {
        # name: model key, requests/month, input, output, latency tolerance, residency, window
        "extraction-companyb": {"model": "claude-haiku-4-5", "requests": 600_000 * ATTEMPTS, "in": 4610, "out": 800,
                             "latency": "minutes", "residency": "us", "tenant": "t-companyb", "window": "all",
                             "note": "CompanyB (Enterprise): posted within 30 minutes"},
        "extraction-standard": {"model": "claude-haiku-4-5", "requests": STD_PLAN_INVOICES * ATTEMPTS * (1 - ws),
                                "in": 4610, "out": 800, "latency": "hours", "residency": "us", "tenant": "pooled",
                                "window": "weekday", "note": "CompanyC, CompanyD, long tail, weekday arrivals: 4 business hours"},
        "extraction-weekend": {"model": "claude-haiku-4-5", "requests": STD_PLAN_INVOICES * ATTEMPTS * ws,
                               "in": 4610, "out": 800, "latency": "deferrable", "residency": "us", "tenant": "pooled",
                               "window": "weekend", "note": "Standard-plan weekend arrivals: SLA clock starts Monday 08:00"},
        "assistant": {"model": "nova-lite", "requests": 180_000, "in": 3000, "out": 300,
                      "latency": "interactive", "residency": "us", "tenant": "all", "window": "all",
                      "note": "policy assistant: retrieved context + question"},
        "dq-classifier": {"model": "nova-micro", "requests": 180_480, "in": 1500, "out": 5,
                          "latency": "minutes", "residency": "us", "tenant": "all", "window": "all", "note": "Chapter 17 S3"},
        "evaluation": {"model": "claude-haiku-4-5", "requests": 157_000 / 3, "in": 4610, "out": 800,
                       "latency": "days", "residency": "us", "tenant": "internal", "window": "all",
                       "note": "Chapter 22 FT run, one per quarter, spread per month"},
    }


def hourly_shape(hours=HOURS, business_peak=3.0, weekend=0.35):
    """Relative load per hour of a 730-hour month (mean 1.0): weekday business-hours peak
    (US Eastern 08:00-18:00), a quieter night, low weekends."""
    raw = []
    for h in range(hours):
        day, hod = divmod(h, 24)
        weekday = day % 7 < 5
        diurnal = 0.25 + (business_peak - 0.25) * max(0.0, math.sin(math.pi * (hod - 7) / 12)) if 7 <= hod <= 19 else 0.25
        raw.append(diurnal * (1.0 if weekday else weekend))
    mean = sum(raw) / hours
    return [x / mean for x in raw]


def tpm_series(cls, kind="in", shape=None):
    """Tokens per minute in each hour for one class, restricted to the class's window."""
    c = CLASSES[cls]
    shape = shape or hourly_shape()
    keep = {"all": lambda h: True, "weekday": lambda h: not _weekend(h), "weekend": _weekend}[c["window"]]
    masked = [x if keep(h) else 0.0 for h, x in enumerate(shape)]
    per_month = c["requests"] * c[kind]
    total = sum(masked)
    return [per_month * x / total / 60 for x in masked]


CLASSES = _classes()
