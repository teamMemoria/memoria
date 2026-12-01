import random
from datetime import UTC, datetime, timedelta

from backend.entities.answer_changes import ChangeSettings, window_start
from backend.entities.inferred_knowledge import AgreementSettings, Claim, learn

START = datetime(2026, 1, 5, tzinfo=UTC)
SCOPE = ("promo_code_invalid", (), "days")
PROMO = frozenset({"promo", "cod", "valid"})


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


def topic_of(answers, dated=True):
    [topic] = learn(
        [
            Claim(f"c{i:03}", SCOPE, answer, PROMO, at=START + timedelta(hours=i))
            if dated
            else Claim(f"c{i:03}", SCOPE, answer, PROMO)
            for i, answer in enumerate(answers)
        ]
    )
    return topic


def test_a_topic_only_counts_the_calls_since_its_answer_changed():
    topic = topic_of(["7"] * 100 + ["30"] * 20)
    settings = AgreementSettings()
    assert topic.votes()[0] == ("7", 100)
    assert topic.decide(settings) == "candidate"

    recent, since = topic.since_change()
    assert recent.votes()[0][0] == "30"
    assert recent.decide(settings) == "candidate"
    assert since == min(recent.times[call] for call in recent.values_by_call)
    assert len(topic.values_by_call) == 120


def test_a_topic_with_a_steady_answer_is_left_alone():
    topic = topic_of(["7"] * 30)
    assert topic.since_change() == (topic, None)


def test_calls_without_dates_cant_be_put_in_order():
    topic = topic_of(["7"] * 100 + ["30"] * 20, dated=False)
    assert topic.since_change() == (topic, None)
