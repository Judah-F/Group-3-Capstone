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