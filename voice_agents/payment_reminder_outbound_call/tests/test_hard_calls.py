from app.brains import MockBrain, take_turn
from app.session import CallSession


def talk(*lines, account="ACC-201"):
    s, b = CallSession(account_id=account), MockBrain()
    for line in lines:
        if not s.ended:
            take_turn(b, s, line)
    return s


def test_birth_year_correction_and_two_digit_year():
    assert talk("yes", "1919, no sorry, 1991").summary()["debt_disclosed"]
    assert talk("yes", "ninety one").summary()["debt_disclosed"]


def test_harassment_means_stop_calling():
    s = talk("stop harassing me, this is the third call today!")
    assert s.summary()["opted_out"] and not s.summary()["debt_disclosed"]
