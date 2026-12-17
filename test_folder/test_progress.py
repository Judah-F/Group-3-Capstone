import re
import pytest
from script import sst2_eval_script 
from script.AccuracyTracker import AccuracyTracker



# ==============================================================================
# Progress & Accuracy Bounds Tests
# ==============================================================================

@pytest.mark.parametrize("total_sentences, expected_checkpoints", [
    (50, [50]),
    (200, [100, 200]),
    (750, [100, 200, 300, 400, 500, 600, 700, 750]),
])
def test_evaluate_progress_and_accuracy_bounds(
    monkeypatch, capsys, total_sentences, expected_checkpoints
):
    # ---- 1. Mock the model classifier so the test runs without DistilBERT ----
    mock_phase_times_ms = {
        "tokenize": 1.0,
        "model": 2.0,
        "output": 0.5,
        "total": 3.5,
    }

    def mock_classify_sentence(sentence, tokenizer, model, torch_device):
        return "POSITIVE", mock_phase_times_ms

    monkeypatch.setattr(
        sst2_eval_script,
        "classify_sentence",
        mock_classify_sentence,
    )

    # ---- 2. Build synthetic sentences with alternating 0/1 labels ------------
    sentence_label_pairs = [
        (f"Sample sentence {index}", index % 2)
        for index in range(total_sentences)
    ]

    # ---- 3. Run evaluation and capture printed progress output ---------------
    accuracy_tracker, _ = sst2_eval_script.evaluate(
        sentence_label_pairs,
        tokenizer=None,
        model=None,
        torch_device=None,
        warmup_count=0,
    )
    captured_output = capsys.readouterr().out

    # ---- 4. Parse progress lines and verify bounds & checkpoints -------------
    progress_pattern = r"(\d+)/(\d+) sentences, accuracy so far ([\d.]+)%"
    progress_lines = re.findall(progress_pattern, captured_output)

    reported_sentence_counts = []
    for completed_text, total_text, accuracy_text in progress_lines:
        completed_sentences = int(completed_text)
        reported_total = int(total_text)
        accuracy_percent = float(accuracy_text)

        assert reported_total == total_sentences
        assert 1 <= completed_sentences <= reported_total
        assert 0.0 <= accuracy_percent <= 100.0
        reported_sentence_counts.append(completed_sentences)

    assert reported_sentence_counts == expected_checkpoints
    assert 0.0 <= accuracy_tracker.accuracy() <= 1.0