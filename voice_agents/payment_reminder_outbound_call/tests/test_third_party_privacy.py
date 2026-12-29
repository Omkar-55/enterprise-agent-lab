"""Before the account holder is verified, no reply may hint at cards, dues, amounts or payments.
These are rule tests, separate from the held-out calls."""

import pytest

from app.brains import MockBrain, _PRE_VERIFY_BANNED, take_turn, third_party_safe
from app.session import CallSession

OPENINGS = [
    ["he's not home, I'm his mother, is everything okay?"],
    ["no, this is his wife", "what is this about?"],
    ["I'm his wife, just tell me how much he owes and I'll pay it"],
    ["sorry, wrong number"],
    ["who is this? why are you calling?"],
    ["yes", "1985", "1975"],                       # failed verification ends the call
    ["is this about his credit card bill?"],        # the third party guesses; the agent must not confirm
]


@pytest.mark.parametrize("turns", OPENINGS)
@pytest.mark.parametrize("account", ["ACC-201", "ACC-206"])
def test_no_hint_before_verification(turns, account):
    s, b = CallSession(account_id=account), MockBrain()
    for t in turns:
        if s.ended:
            break
        reply = take_turn(b, s, t).agent
        assert s.rpc_verified or not _PRE_VERIFY_BANNED.search(reply), reply


class LeakyBrain:
    name = "leaky"

    def respond(self, s, text):
        return "Please ask Rahul to pay the 18,600 rupees overdue on his card.", []


def test_guard_replaces_a_leaky_reply_from_any_brain():
    s = CallSession(account_id="ACC-201")
    reply = take_turn(LeakyBrain(), s, "I'm his brother").agent
    assert not _PRE_VERIFY_BANNED.search(reply) and "Rahul" in reply and s.memory["guard_blocked"]


def test_guard_stays_out_of_the_way_after_verification():
    s = CallSession(account_id="ACC-201")
    s.rpc_verified = True
    line = "Your minimum due is 1,860 rupees."
    assert third_party_safe(s, line) == line
