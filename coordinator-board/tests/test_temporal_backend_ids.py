from board.temporal_backend import roll_call_id


def test_roll_call_id_fits_help_box_limit():
    rid = roll_call_id(1_830_000_000)
    assert rid.isalnum() and len(rid) <= 8
    assert roll_call_id(0) == "0"
