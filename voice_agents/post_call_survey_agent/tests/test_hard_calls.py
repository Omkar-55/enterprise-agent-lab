from app.scores import parse_score


def test_corrections_and_lone_for():
    assert parse_score("six... no actually make it eight", 0, 10).value == 8
    assert parse_score("for", 1, 5).value == 4
    assert parse_score("5, no complaints", 1, 5).value == 5
