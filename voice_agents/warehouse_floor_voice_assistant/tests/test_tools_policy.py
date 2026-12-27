from app.session import ShiftSession
from app.tools import run_tool


def _start(worker="W17"):
    s = ShiftSession(worker_id=worker)
    run_tool(s, "next_pick", {})
    return s


def test_pick_needs_correct_check_digits():
    s = _start()
    res, err = run_tool(s, "confirm_pick", {"task_id": "PK-501", "picked_qty": 6, "check_digits": "12"})
    assert err and "Check digits" in res["error"]
    assert s.wh.bins["A12-03"]["qty"] == 48  # stock untouched


def test_good_pick_decrements_stock():
    s = _start()
    res, err = run_tool(s, "confirm_pick", {"task_id": "PK-501", "picked_qty": 6, "check_digits": "47"})
    assert not err and s.wh.bins["A12-03"]["qty"] == 42


def test_short_pick_creates_exception():
    s = _start()
    s.wh.picks["W17"][0]["done"] = True
    res, _ = run_tool(s, "confirm_pick", {"task_id": "PK-502", "picked_qty": 12, "check_digits": "90"})
    assert res["shortage_exception"]["short_by"] == 3


def test_cannot_confirm_someone_elses_task():
    s = _start("W22")
    res, err = run_tool(s, "confirm_pick", {"task_id": "PK-501", "picked_qty": 6, "check_digits": "47"})
    assert err


def test_over_picking_is_refused():
    s = _start()
    _, err = run_tool(s, "confirm_pick", {"task_id": "PK-501", "picked_qty": 60, "check_digits": "47"})
    assert err


def test_injury_is_always_high_and_pages():
    s = ShiftSession()
    res, _ = run_tool(s, "report_incident", {"type": "injury", "location": "dock 2", "severity": "low", "description": "cut"})
    assert res["severity"] == "high" and res["supervisor_paged"] and s.wh.pages


def test_large_count_variance_waits_for_supervisor():
    s = ShiftSession()
    res, _ = run_tool(s, "submit_cycle_count", {"bin": "C07-02", "counted_qty": 200})
    assert res["status"] == "pending_supervisor_approval" and s.wh.bins["C07-02"]["qty"] == 260


def test_supervisor_can_post_large_count():
    s = ShiftSession(worker_id="S01")
    res, _ = run_tool(s, "submit_cycle_count", {"bin": "c07-02", "counted_qty": 200})
    assert res["status"] == "posted" and s.wh.bins["C07-02"]["qty"] == 200


def test_find_item_by_alias():
    s = ShiftSession()
    res, _ = run_tool(s, "find_item", {"query": "cooking oil"})
    assert [m["sku"] for m in res["matches"]] == ["SKU-1004"]
