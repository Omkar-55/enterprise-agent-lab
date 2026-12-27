from datetime import date, datetime

from app.data import Ledger
from app.dates import parse_date, parse_datetime
from app.policy import can_call

IST = "+05:30"


def acct(acc_id):
    return Ledger().accounts[acc_id]


def at(hhmm: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-29T{hhmm}:00{IST}")


def test_window_uses_customers_own_time_zone():
    # 19:30 IST is 18:00 in Dubai: India closed, Dubai open
    assert can_call(acct("ACC-201"), at("19:30"))[0] is False
    assert can_call(acct("ACC-205"), at("19:30"))[0] is True


def test_window_edges():
    assert can_call(acct("ACC-201"), at("08:00"))[0] is True
    assert can_call(acct("ACC-201"), at("07:59"))[0] is False
    assert can_call(acct("ACC-201"), at("18:59"))[0] is True
    assert can_call(acct("ACC-201"), at("19:00"))[0] is False


def test_consent_opt_out_and_attempts_block():
    assert "consent" in can_call(acct("ACC-203"), at("11:00"))[1]
    assert "opted out" in can_call(acct("ACC-204"), at("11:00"))[1]
    assert "attempt" in can_call(acct("ACC-206"), at("11:00"))[1]


def test_spoken_dates():
    today = date(2026, 12, 29)  # Tuesday
    assert parse_date("I'll pay on Friday", today) == date(2027, 1, 1)
    assert parse_date("by the 3rd", today) == date(2027, 1, 3)
    assert parse_date("tomorrow", today) == date(2026, 12, 30)
    assert parse_date("no idea", today) is None


def test_spoken_times():
    now = datetime(2026, 12, 29, 11, 30)
    assert parse_datetime("tomorrow at 5 pm", now) == datetime(2026, 12, 30, 17, 0)
    assert parse_datetime("in the evening", now).hour == 18
