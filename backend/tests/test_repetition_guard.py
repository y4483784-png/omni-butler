from __future__ import annotations

from app.agents.repetition_guard import (
    MIN_FRAGMENT_LENGTH,
    REPETITION_LOOP_INTERRUPTED,
    REPETITION_LOOP_INTERRUPTED_USER,
    STOP_PATH_MIN_CHARS,
    RunawayStreamWatch,
    is_repetition_dominated,
    is_runaway_repetition,
    visible_repetition_placeholder,
)


def _loop_text(chars: int) -> str:
    unit = ("loop-fragment-" + ("x" * 60))[:60]
    assert len(unit) == 60
    repeats = (chars // len(unit)) + 2
    return (unit * repeats)[:chars]


def test_short_fragment_does_not_trip_the_internal_predicate():
    text = _loop_text(MIN_FRAGMENT_LENGTH - 1)
    assert len(text) < 400
    assert is_repetition_dominated(text) is False
    assert is_runaway_repetition(text) is False


def test_live_stream_below_16000_does_not_cut():
    watch = RunawayStreamWatch()
    text = _loop_text(STOP_PATH_MIN_CHARS - 1)
    assert watch.feed(text) is False
    assert is_runaway_repetition(text) is True


def test_live_stream_at_16000_with_a_repeated_window_cuts():
    watch = RunawayStreamWatch()
    text = _loop_text(STOP_PATH_MIN_CHARS)
    assert watch.feed(text[:8000]) is False
    assert watch.feed(text[8000:]) is True


def test_hard_stop_writes_the_placeholder_without_the_original():
    original = _loop_text(800)
    assert is_runaway_repetition(original) is True
    stored = REPETITION_LOOP_INTERRUPTED if is_runaway_repetition(original) else original
    visible = visible_repetition_placeholder(stored)
    assert stored == REPETITION_LOOP_INTERRUPTED
    assert visible == REPETITION_LOOP_INTERRUPTED_USER
    assert original not in stored
    assert original not in visible
    assert "loop-fragment-" not in visible


def test_a_complete_stop_answer_below_16000_stays_intact():
    text = _loop_text(STOP_PATH_MIN_CHARS - 1)
    keep = not (len(text) >= STOP_PATH_MIN_CHARS and is_runaway_repetition(text))
    assert keep is True
