import pytest
from script.AccuracyTracker import AccuracyTracker

def test_accuracy_is_never_negative():
    tracker = AccuracyTracker()

    # Empty state
    assert tracker.accuracy() >= 0.0

    # All incorrect predictions
    tracker.record("NEGATIVE", 1)
    tracker.record("POSITIVE", 0)
    assert tracker.accuracy() >= 0.0

    # Mixed predictions
    tracker.record("POSITIVE", 1)
    assert tracker.accuracy() >= 0.0

def test_cross_format_matching():
    tracker = AccuracyTracker()
    tracker.record("POSITIVE", 1)
    tracker.record("LABEL_0", 0)
    tracker.record(" positive ", "1")
    tracker.record("NEGATIVE", 1)  # mismatch

    assert tracker.correct == 3
    assert tracker.total == 4
    assert tracker.accuracy() == pytest.approx(0.75)


@pytest.mark.parametrize("bad_pred, bad_true", [
    ("NEUTRAL", 1),
    ("POSITIVE", 2),
    ("", 0),
    (None, 1),
    ("foo", "bar"),
])
def test_invalid_labels_raise_and_preserve_state(bad_pred, bad_true):
    tracker = AccuracyTracker()
    with pytest.raises(ValueError):
        tracker.record(bad_pred, bad_true)

    assert tracker.total == 0
    assert tracker.correct == 0    