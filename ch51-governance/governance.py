#!/usr/bin/env python3
"""Who can approve a new model or a capacity commitment? Chapter 51.

Formula 51.1 (choose the approver tier for a decision):
  expected cost(tier) = P(tier lets a wrong decision through) x exposure  +  wait days(tier) x value per day
  approver            = the tier with the lowest expected cost
exposure        = what a wrong decision costs before it can be reversed: for a reversible change, the loss until
                  Chapters 47 and 49 detect it and someone rolls it back; for a commitment, the share likely
                  to go unused, or all of it when it is insurance rather than a discount
value per day   = what waiting costs: the saving or capacity the decision brings, per day
Tier error rates and waits are [ILLUSTRATIVE]; exposures and savings come from the chapters named.
Status: [TESTED-OFFLINE].
"""
TIERS = {   # name: (P(wrong decision passes), wait in days)
    "feature owner": (0.20, 0.5),
    "architecture review": (0.10, 5.0),
    "FinOps and finance": (0.05, 7.0),
    "CFO": (0.04, 12.0),
}
DECISIONS = {   # name: (exposure USD, value per day USD, reversible, source)
    "canary a new on-demand model at 5%": (600.0, 30.0, True, "Chapter 43: Sonnet 5.5 canary, 16 days"),
    "promote a model to 100% after its canary passed": (3_000.0, 327.0, True,
                                                         "Chapter 25: Haiku 5.5 parity saves USD 9.8k a month"),
    "raise an agent turn cap": (170.0, 10.0, True, "Chapter 42: loopers cost USD 736 a month"),
    "buy a 3-year Compute Savings Plan, USD 0.56/h": (4_400.0, 10.0, False,
                                                      "Chapter 36: USD 14.7k committed, saves USD 304 a month"),
    "buy a 5-day Capacity Block for training": (26_000.0, 200.0, False,
                                                "Chapter 21: no cancellation; schedule slips cost a day each"),
    "buy 6-month Provisioned Throughput, one model unit": (132_492.0, 0.0, False,
                                                           "Chapter 24: USD 22,082 a month of insurance"),
}


def expected_cost(decision, tier):
    exposure, per_day = DECISIONS[decision][:2]
    p, wait = TIERS[tier]
    return p * exposure + wait * per_day


def approver(decision):
    return min(TIERS, key=lambda t: expected_cost(decision, t))


def main():
    print("Formula 51.1: expected cost of each approver tier, USD [ILLUSTRATIVE tiers]\n")
    print(f"  {'decision':50s}" + "".join(f"{t:>20s}" for t in TIERS) + "   approver")
    for d in DECISIONS:
        print(f"  {d:50s}" + "".join(f"{expected_cost(d, t):20,.0f}" for t in TIERS) + f"   {approver(d)}")


if __name__ == "__main__":
    main()
