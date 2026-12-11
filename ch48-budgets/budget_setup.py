#!/usr/bin/env python3
"""Lab 48.1: the stops and alerts that Chapter 48 chose, created from the management (payer) account.

ai_budget()          a daily AI cost budget on Bedrock token spend (PublicOnDemandCost) for chosen linked accounts,
                     with an SNS alert at the given percentages
block_bedrock()      a BLOCK_SERVICE budget action on that budget: at 100% AWS Budgets updates its managed SCP to deny
                     bedrock:InvokeModel*, bedrock:CreateModelInvocationJob and bedrock-mantle:CreateInference in the
                     linked accounts until the next period starts or the amount is raised
principal_budget()   a per-principal AI cost budget (preview): each IAM principal gets its own limit; alerts only
principal_status()   DescribeBudgetSpendForPrincipal: is this principal WITHIN_LIMIT or at LIMIT_REACHED, per budget
CompanyASaaSProd: production gets a 150% alert budget (Chapter 47) and a separate blocking budget at 5x a normal day;
each sandbox account gets a monthly blocking budget of USD 500.
Status: [TESTED-OFFLINE] with botocore Stubber; [UNTESTED] against AWS. The filter that the console writes for
"Bedrock: Inference Model (Token)" is [UNTESTED]: create one budget in the console and compare with describe_budget.
"""
TOKEN_GROUP = "Bedrock: Inference Model (Token)"
SLR = "arn:aws:iam::{payer}:role/aws-service-role/budgets.amazonaws.com/AWSServiceRoleForBudgetsActionExecution"


def _filter(accounts, principals=None):
    parts = [{"Dimensions": {"Key": "USAGE_TYPE_GROUP", "Values": [TOKEN_GROUP]}},
             {"Dimensions": {"Key": "LINKED_ACCOUNT", "Values": list(accounts)}}]
    if principals:
        parts.append({"Dimensions": {"Key": "IAM_PRINCIPAL", "Values": list(principals)}})
    return {"And": parts}


def _alerts(topic, percents):
    return [{"Notification": {"NotificationType": "ACTUAL", "ComparisonOperator": "GREATER_THAN",
                              "Threshold": float(p), "ThresholdType": "PERCENTAGE"},
             "Subscribers": [{"SubscriptionType": "SNS", "Address": topic}]} for p in percents]


def ai_budget(budgets, payer, name, amount_usd, accounts, topic, period="DAILY", alert_percents=(100,)):
    budgets.create_budget(AccountId=payer, Budget={
        "BudgetName": name, "BudgetLimit": {"Amount": f"{amount_usd:.2f}", "Unit": "USD"},
        "TimeUnit": period, "BudgetType": "COST", "Metrics": ["PublicOnDemandCost"],
        "FilterExpression": _filter(accounts)},
        NotificationsWithSubscribers=_alerts(topic, alert_percents))
    return name


def block_bedrock(budgets, payer, name, topic, approval="AUTOMATIC"):
    r = budgets.create_budget_action(
        AccountId=payer, BudgetName=name, NotificationType="ACTUAL", ActionType="BLOCK_SERVICE",
        ActionThreshold={"ActionThresholdValue": 100.0, "ActionThresholdType": "PERCENTAGE"},
        Definition={"BlockServiceActionDefinition": {"Service": "BEDROCK"}},
        ExecutionRoleArn=SLR.format(payer=payer), ApprovalModel=approval,
        Subscribers=[{"SubscriptionType": "SNS", "Address": topic}])
    return r["ActionId"]


def principal_budget(budgets, payer, name, amount_usd, accounts, principals, topic, period="DAILY"):
    budgets.create_budget(AccountId=payer, Budget={
        "BudgetName": name, "BudgetLimit": {"Amount": f"{amount_usd:.2f}", "Unit": "USD"},
        "TimeUnit": period, "BudgetType": "COST", "Metrics": ["PublicOnDemandCost"],
        "SpendAttributions": ["IAM_PRINCIPAL"],
        "BudgetLimitDimensions": [{"Type": "DIMENSION", "Key": "IAM_PRINCIPAL"}],
        "FilterExpression": _filter(accounts, principals)},
        NotificationsWithSubscribers=_alerts(topic, (80, 100)))
    return name


def principal_status(budgets, payer, principal_arn):
    out, token = {}, None
    while True:
        kw = {"AccountId": payer, "Principal": {"Type": "IAM_PRINCIPAL", "Id": principal_arn}}
        if token:
            kw["NextToken"] = token
        r = budgets.describe_budget_spend_for_principal(**kw)
        for item in r["SpendByBudget"]:
            out[item["BudgetName"]] = (float(item["Spend"]["Amount"]), float(item["BudgetLimit"]["Amount"]),
                                       item["LimitStatus"])
        token = r.get("NextToken")
        if not token:
            return out
