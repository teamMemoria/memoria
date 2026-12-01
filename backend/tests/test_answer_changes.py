import random

from backend.entities.answer_changes import ChangeSettings, window_start


def test_a_steady_answer_keeps_all_its_calls():
    assert window_start(["7"] * 40) == 0


def test_a_steady_mix_keeps_all_its_calls():
    assert window_start(["7", "30"] * 30) == 0


def test_random_calls_with_the_same_mix_dont_look_like_a_change():
    rng = random.Random(1)
    streams = [[rng.choice("7773") for _ in range(60)] for _ in range(200)]
    assert not any(window_start(stream) for stream in streams)


def test_a_handful_of_new_answers_isnt_enough():
    assert window_start(["7"] * 100 + ["30"] * 6) == 0


def test_a_switch_drops_the_calls_from_before_it():
    answers = ["7"] * 100 + ["30"] * 20
    start = window_start(answers)
    window = answers[start:]
    # A few of the last old answers can stay, but most of history is gone.
    assert 80 < start < 100
    assert window.count("30") / len(window) >= 0.7


def test_a_stricter_delta_needs_more_calls():
    answers = ["7"] * 100 + ["30"] * 8
    assert window_start(answers) > 0
    assert window_start(answers, ChangeSettings(delta=1e-6)) == 0


def test_short_streams_never_change():
    assert window_start([]) == 0
    assert window_start(["7"]) == 0
    assert window_start(["7", "30"]) == 0
