

def test_plate_letter_names_and_double():
    from app.tools import normalise_reg
    assert normalise_reg("kay ay oh three em ex four five two one") == "KA03MX4521"
    assert normalise_reg("K A zero one A B double seven four four") == "KA01AB7744"
