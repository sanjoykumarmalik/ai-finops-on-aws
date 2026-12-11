import datetime as dt
import pathlib

import boto3
import pytest
from botocore.stub import Stubber

import job_cost
import launch_spot_job
import make_gl_data
import spot_planner
import sqltest
from tiered_prices import Tiers

KW = dict(region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
HERE = pathlib.Path(__file__).resolve().parent
T0 = dt.datetime(2026, 11, 3, tzinfo=dt.timezone.utc)


def _desc(name, spot, training, billable, itype="ml.g6.xlarge", n=1, warm=None):
    d = {"TrainingJobName": name, "TrainingJobArn": f"arn:aws:sagemaker:us-east-1:1:training-job/{name}",
         "ModelArtifacts": {"S3ModelArtifacts": "s3://b/m"}, "TrainingJobStatus": "Completed",
         "SecondaryStatus": "Completed", "AlgorithmSpecification": {"TrainingInputMode": "File"},
         "ResourceConfig": {"InstanceType": itype, "InstanceCount": n, "VolumeSizeInGB": 10},
         "StoppingCondition": {"MaxRuntimeInSeconds": 3600}, "CreationTime": T0,
         "EnableManagedSpotTraining": spot, "TrainingTimeInSeconds": training, "BillableTimeInSeconds": billable}
    if spot:
        d["CheckpointConfig"] = {"S3Uri": "s3://b/c/"}
    if warm is not None:
        d["WarmPoolStatus"] = {"Status": "Terminated", "ResourceRetainedBillableTimeInSeconds": warm}
    return d


def test_job_cost_formulas():
    t = Tiers()
    od = job_cost.job_cost(_desc("a", False, 10_800, 10_800, warm=900), t)
    assert od["compute_usd"] == pytest.approx(3 * 1.127) and od["warm_pool_usd"] == pytest.approx(0.25 * 1.127)
    sp = job_cost.job_cost(_desc("b", True, 10_800, 3_780), t)
    assert sp["spot_saving_pct"] == pytest.approx(65.0) and sp["compute_usd"] == pytest.approx(1.05 * 1.127)
    big = job_cost.job_cost(_desc("c", False, 3600, 3600, itype="ml.p5.48xlarge", n=2), t)
    assert big["compute_usd"] == pytest.approx(2 * 63.296)


def test_job_cost_via_stubbed_api():
    sm = boto3.client("sagemaker", **KW)
    st = Stubber(sm)
    st.add_response("list_training_jobs", {"TrainingJobSummaries": [
        {"TrainingJobName": "companyasaasprod-gl-1", "TrainingJobArn": "arn:aws:sagemaker:us-east-1:1:training-job/companyasaasprod-gl-1",
         "CreationTime": T0, "TrainingJobStatus": "Completed"}]},
        {"NameContains": "companyasaasprod-gl", "MaxResults": 50, "StatusEquals": "Completed"})
    st.add_response("describe_training_job", _desc("companyasaasprod-gl-1", True, 3600, 1260, itype="ml.m5.xlarge"),
                    {"TrainingJobName": "companyasaasprod-gl-1"})
    with st:
        names = job_cost.list_jobs(sm, "companyasaasprod-gl")
        row = job_cost.job_cost(sm.describe_training_job(TrainingJobName=names[0]), Tiers())
    assert row["compute_usd"] == pytest.approx(0.35 * 0.23)


def test_spot_request_shape_and_guard():
    req = launch_spot_job.request("companyasaasprod-gl-v7", "arn:aws:iam::1:role/r", "bkt", "gl-v7")
    assert req["EnableManagedSpotTraining"] is True
    assert req["StoppingCondition"]["MaxWaitTimeInSeconds"] >= req["StoppingCondition"]["MaxRuntimeInSeconds"]
    assert req["CheckpointConfig"]["S3Uri"].endswith("/checkpoints/gl-v7/")
    sm = boto3.client("sagemaker", **KW)
    st = Stubber(sm)
    st.add_response("create_training_job", {"TrainingJobArn": "arn:aws:sagemaker:us-east-1:1:training-job/companyasaasprod-gl-v7"}, req)
    with st:
        sm.create_training_job(**req)
    with pytest.raises(ValueError):
        launch_spot_job.request("n", "r", "b", "v", max_runtime=3600, max_wait=1800)
    od = launch_spot_job.request("n", "r", "b", "v", spot=False)
    assert "CheckpointConfig" not in od and "MaxWaitTimeInSeconds" not in od["StoppingCondition"]


def test_spot_planner_checkpointing_matters_for_long_multi_node_jobs():
    short = spot_planner.compare(3, 1.127, 1, 0.65, 0.05, 0.1, 0.5, 0.01, max_wait_h=12)
    assert short["spot_no_ckpt_usd"] < short["on_demand_usd"] and short["spot_ckpt_completion"] == 1.0
    long = spot_planner.compare(48, 5.752, 8, 0.65, 0.05, 0.1, 0.5, 0.01, max_wait_h=192)
    assert long["spot_no_ckpt_completion"] < 0.05
    assert long["spot_ckpt_usd"] < long["on_demand_usd"] < long["spot_no_ckpt_usd"]
    w = spot_planner.warm_pool_compare(20, 0.25, 0.08, 0.02, 0.25, 1.127)
    assert w["saving_usd"] > 0
    assert spot_planner.warm_pool_compare(20, 0.25, 0.08, 2.0, 0.25, 1.127)["saving_usd"] < 0


def test_training_query_and_data(tmp_path):
    make_gl_data.main(str(tmp_path / "t.csv"), str(tmp_path / "v.csv"), 100)
    assert len((tmp_path / "t.csv").read_text().splitlines()) == 90
    con = sqltest.companyasaasprod_db()
    for job, ver, ut, hrs, cost in (("j1", "gl-v7", "USE1-Train:ml.m5.xlarge", 0.35, 0.0805),
                                    ("j2", "gl-v7", "USE1-Train:ml.m5.xlarge", 0.40, 0.092),
                                    ("j3", None, "USE1-Train:ml.g6.xlarge", 3.0, 3.381)):
        tags = "MAP {'resourceTags/model_version': '" + ver + "'}" if ver else "MAP {'accountTag/env': 'prod'}"
        con.execute(f"""INSERT INTO cur (billing_period, line_item_product_code, line_item_line_item_type,
                        line_item_usage_type, line_item_resource_id, line_item_usage_amount, line_item_unblended_cost, tags)
                        VALUES ('2026-11', 'AmazonSageMaker', 'Usage', '{ut}', '{job}', {hrs}, {cost}, {tags})""")
    df = sqltest.run(con, HERE / "sql/20-01-training-cost-by-model-version.sql")
    got = {(r.model_version, r.instance_type): (r.jobs, r.cost) for r in df.itertuples()}
    assert got[("gl-v7", "ml.m5.xlarge")] == (2, 0.17) and got[("(untagged)", "ml.g6.xlarge")][1] == 3.38
