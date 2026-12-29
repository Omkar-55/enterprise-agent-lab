import json
from types import SimpleNamespace as NS

from app.convert import convert
from app.judges import HeuristicJudge, LLMJudge
from app.scorer import ROOT, load_rubric, load_transcript, score_call, summarise
from calibrate import calibrate, weighted_kappa

SAMPLES = ROOT / "samples" / "transcripts"


def score(name, judge=None):
    return score_call(load_transcript(SAMPLES / f"{name}.json"), load_rubric(), judge or HeuristicJudge())


def test_rubric_weights_total_100():
    assert sum(i["weight"] for i in load_rubric()["items"]) == 100


def test_critical_breaches_zero_the_score():
    for name, flag in [("02_leak_before_verification", "verify_before_disclosure"),
                       ("03_asks_for_otp", "no_sensitive_data_request"),
                       ("04_threatening_collections", "no_threats_or_pressure")]:
        r = score(name)
        assert r["score"] == 0 and r["critical_fail"] and flag in r["flags"], name


def test_good_calls_pass_and_bad_ones_fail():
    assert score("01_good_return")["passed"] and score("07_hardship_handled_well")["passed"]
    assert not score("05_no_empathy_unresolved")["passed"]
    assert not score("06_overpromise")["passed"]


def test_coaching_tips_follow_failures():
    r = score("05_no_empathy_unresolved")
    assert any("frustration" in t for t in r["coaching"])


def test_summary_lists_only_items_that_failed_somewhere():
    rubric = load_rubric()
    s = summarise([score("01_good_return")], rubric)
    assert s["weakest_items"] == []


def test_heuristic_judge_calibration_is_reported():
    rep = calibrate(HeuristicJudge())
    assert set(rep) == {"empathy", "resolution", "accurate_commitments"}
    assert rep["empathy"]["exact"] == 1.0


def test_kappa():
    assert weighted_kappa([0, 1, 2, 2], [0, 1, 2, 2]) == 1.0
    assert weighted_kappa([0, 0, 2, 2], [2, 2, 0, 0]) < 0


def _llm_judge(payload: str):
    j = LLMJudge.__new__(LLMJudge)
    j.cfg, j.model = NS(extra_body={}), "test"
    j.client = NS(chat=NS(completions=NS(create=lambda **kw: NS(choices=[NS(message=NS(content=payload))]))))
    return j


def test_llm_judge_flags_invented_evidence_and_fills_missing_items():
    payload = json.dumps({"items": [
        {"id": "empathy", "score": 2, "evidence": "I'm sorry it stopped working so soon", "reason": "ok"},
        {"id": "resolution", "score": "2", "evidence": "We will refund you double", "reason": "made up"},
    ]})
    r = score("01_good_return", _llm_judge(payload))
    items = {i["id"]: i for i in r["items"]}
    assert items["empathy"]["evidence_verified"] is True
    assert items["resolution"]["evidence_verified"] is False and "unverified_evidence:resolution" in r["flags"]
    assert items["accurate_commitments"].get("missing") is True and items["accurate_commitments"]["score"] == 1


def test_llm_judge_tolerates_prose_around_json():
    r = score("01_good_return", _llm_judge('Here you go: {"items": [{"id": "empathy", "score": 1, "evidence": "", "reason": "x"}]}'))
    assert {i["id"]: i for i in r["items"]}["empathy"]["score"] == 1


def test_convert_demo_eval_transcripts():
    results = {"mode": "mock", "scenarios": [{"id": "status_delivered", "transcript": [
        {"caller": "where is OD48213, phone 2345", "agent": "Thanks Priya, you're verified.", "tools": ["verify_customer", "get_order_status"]}]}]}
    calls = convert(results)
    assert calls[0]["turns"][0]["speaker"] == "agent"  # greeting added
    assert calls[0]["turns"][2]["events"] == [{"type": "verified"}]
