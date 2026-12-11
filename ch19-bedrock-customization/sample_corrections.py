#!/usr/bin/env python3
"""Write a synthetic corrections file for Lab 19.1 (no customer data). Status: [TESTED-OFFLINE]."""
import json
import random
import sys


def main(n=1200, seed=19, out=sys.stdout):
    r = random.Random(seed)
    tenants = [("t-companyb", .5), ("t-companyc", .21), ("t-companyd", .04), ("t-longtail", .25)]
    for i in range(n):
        t = r.choices([a for a, _ in tenants], [w for _, w in tenants])[0]
        text = f"INVOICE {i} " + " ".join(f"line item {j} qty {r.randint(1, 9)} price {r.random() * 100:.2f}"
                                         for j in range(r.randint(200, 900)))
        cj = json.dumps({"invoice_number": str(i), "total": 1}) if r.random() > 0.01 else "{oops"
        out.write(json.dumps({"invoice_id": f"inv-{i}", "tenant_id": t, "ocr_text": text if r.random() > 0.02 else "DUP",
                              "corrected_json": cj, "reviewed_at": f"2026-11-{r.randint(1, 30):02d}"}) + "\n")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1200)
