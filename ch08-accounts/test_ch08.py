import json, pathlib
from quota_headroom import peak_tpm
HERE = pathlib.Path(__file__).resolve().parent

def test_peak_tpm_companyb():
    rpm, tpm = peak_tpm(600000, 3.0, 10, 6000, 1500, 0.045)
    assert round(rpm, 1) == 104.5 and round(tpm) == 783750

def test_max_tokens_matters():
    _, a = peak_tpm(600000, 3.0, 10, 6000, 1500, 0.045)
    _, b = peak_tpm(600000, 3.0, 10, 6000, 1000, 0.045)
    assert a / b > 1.07

def test_scp_shape():
    p = json.loads((HERE / "scp-ai-sandbox-guardrails.json").read_text())
    assert all(s["Effect"] == "Deny" for s in p["Statement"])
    assert len(json.dumps(p, separators=(",", ":"))) < 5120
