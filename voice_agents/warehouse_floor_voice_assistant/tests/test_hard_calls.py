from app.brains import clean_floor_speech


def test_floor_speech_cleanup():
    assert clean_floor_speech("picked five, no sorry, six, check four seven") == "picked six, check four seven"
    assert clean_floor_speech("picked six check for seven") == "picked six check four seven"
    assert clean_floor_speech("bin A twelve dash oh three") == "bin A twelve oh three"
