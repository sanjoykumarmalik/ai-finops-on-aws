#!/usr/bin/env python3
"""Synthetic GL-coding data for Lab 20.1: label (GL account index) first, no header, as the
SageMaker built-in XGBoost algorithm expects for text/csv. No customer data.
Status: [TESTED-OFFLINE]."""
import random
import sys


def rows(n=20_000, seed=20, classes=12):
    r = random.Random(seed)
    for _ in range(n):
        gl = r.randrange(classes)
        amount = r.lognormvariate(4 + gl * 0.2, 0.6)
        vendor_bucket = (gl * 7 + r.randrange(3)) % 50
        tax_rate = [0, 0.05, 0.2][gl % 3]
        qty = r.randint(1, 20)
        yield [gl, round(amount, 2), vendor_bucket, tax_rate, qty, round(amount / qty, 2), r.random()]


def main(path_train="train.csv", path_val="validation.csv", n=20_000):
    data = list(rows(n))
    cut = int(n * 0.9)
    for path, part in ((path_train, data[:cut]), (path_val, data[cut:])):
        with open(path, "w") as f:
            for row in part:
                f.write(",".join(str(x) for x in row) + "\n")
    print(f"wrote {cut} train and {n - cut} validation rows")


if __name__ == "__main__":
    main(*sys.argv[1:3])
