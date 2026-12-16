"""
SST-2 Evaluation Script

Runs the SST-2 fine-tuned DistilBERT model over the SST-2 validation set,
one sentence at a time, and reports accuracy and the time of each phase.

Phases timed for every sentence:
    tokenize - sentence to model input tensors
    model    - DistilBERT forward pass
    output   - softmax and label lookup
    total    - all three phases together

The tokenizer and model are called directly instead of pipeline(),
because pipeline() tokenizes again internally, which hides the real
tokenize time (SJ's email, Dec 10).

"""

import argparse
import statistics
import time
from typing import Dict
from typing import List
from typing import Optional
from typing import Tuple

import pyarrow.parquet as pq
import torch
from transformers import AutoModelForSequenceClassification
from transformers import AutoTokenizer

from AccuracyTracker import AccuracyTracker
from SST2 import MAX_LENGTH
from SST2 import SENTIMENT_MODEL
from SST2 import download_sst2

# phases timed for every sentence, in the order they run
PHASE_NAMES = ("tokenize", "model", "output", "total")


def load_sentences(parquet_path: str,
                   sentence_limit: Optional[int] = None) -> List[Tuple[str, int]]:
    """Loads SST-2 sentences and their labels from the parquet file.

    Args:
        parquet_path (str): Path to the SST-2 validation parquet file.
        sentence_limit (int, optional): Number of sentences to keep.
            Keeps all sentences when None.

    Returns:
        list[tuple[str, int]]: (sentence, label) pairs, where label 0 is
            negative and 1 is positive.
    """
    # read only the two columns we need
    table_columns = pq.read_table(parquet_path, columns=["sentence", "label"]).to_pydict()
    # pair each sentence with its label
    sentence_label_pairs = list(zip(table_columns["sentence"], table_columns["label"]))
    # keep only the first sentences when a limit is given
    if sentence_limit is not None:
        sentence_label_pairs = sentence_label_pairs[:sentence_limit]
    return sentence_label_pairs


def load_model(model_name: str) -> Tuple[AutoTokenizer,
                                         AutoModelForSequenceClassification,
                                         torch.device]:
    """Loads the tokenizer and sentiment model.

    Args:
        model_name (str): Hugging Face model id.

    Returns:
        tuple: (tokenizer, model, torch_device).
    """
    # use the GPU if there is one, otherwise the CPU
    torch_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {torch_device}")
    # load the tokenizer that matches the model
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    # load the model and switch it to inference mode
    model = AutoModelForSequenceClassification.from_pretrained(model_name)
    model.to(torch_device).eval()
    return tokenizer, model, torch_device


def classify_sentence(sentence: str,
                      tokenizer: AutoTokenizer,
                      model: AutoModelForSequenceClassification,
                      torch_device: torch.device) -> Tuple[str, Dict[str, float]]:
    """Classifies one sentence and times each phase.

    Args:
        sentence (str): The sentence to classify.
        tokenizer (AutoTokenizer): Tokenizer for the model.
        model (AutoModelForSequenceClassification): The sentiment model.
        torch_device (torch.device): Device the model runs on.

    Returns:
        tuple[str, dict[str, float]]: The predicted label (e.g. "POSITIVE")
            and the time of each phase in milliseconds.
    """
    # phase 1: tokenize the sentence into model inputs
    tokenize_start = time.perf_counter()
    model_inputs = tokenizer(sentence,
                             return_tensors="pt",
                             truncation=True,
                             max_length=MAX_LENGTH).to(torch_device)

    # phase 2: run the model without tracking gradients
    model_start = time.perf_counter()
    with torch.no_grad():
        logits = model(**model_inputs).logits
    # a GPU runs ahead of Python, so wait for it to finish before timing
    if torch_device.type == "cuda":
        torch.cuda.synchronize()

    # phase 3: turn the model output into a label
    output_start = time.perf_counter()
    probabilities = torch.softmax(logits, dim=-1)[0]
    predicted_label = model.config.id2label[int(probabilities.argmax())]
    output_end = time.perf_counter()

    # convert each phase from seconds to milliseconds
    phase_times_ms = {
        "tokenize": (model_start - tokenize_start) * 1000,
        "model": (output_start - model_start) * 1000,
        "output": (output_end - output_start) * 1000,
        "total": (output_end - tokenize_start) * 1000,
    }
    return predicted_label, phase_times_ms


def evaluate(sentence_label_pairs: List[Tuple[str, int]],
             tokenizer: AutoTokenizer,
             model: AutoModelForSequenceClassification,
             torch_device: torch.device,
             warmup_count: int = 5) -> Tuple[AccuracyTracker, Dict[str, List[float]]]:
    """Runs every sentence once, recording accuracy and phase times.

    Args:
        sentence_label_pairs (list[tuple[str, int]]): Sentences and labels.
        tokenizer (AutoTokenizer): Tokenizer for the model.
        model (AutoModelForSequenceClassification): The sentiment model.
        torch_device (torch.device): Device the model runs on.
        warmup_count (int): Untimed runs first, because the first runs are
            slower than the rest.

    Returns:
        tuple[AccuracyTracker, dict[str, list[float]]]: The accuracy tracker
            and the list of times for each phase, in milliseconds.
    """
    # warm up the model; these results are thrown away
    for warmup_sentence, _ in sentence_label_pairs[:warmup_count]:
        classify_sentence(warmup_sentence, tokenizer, model, torch_device)

    # one tracker for accuracy and one list of times per phase
    accuracy_tracker = AccuracyTracker()
    phase_times_ms = {phase_name: [] for phase_name in PHASE_NAMES}
    sentence_count = len(sentence_label_pairs)

    # feed the sentences in one at a time
    for sentence_number, (sentence, true_label) in enumerate(sentence_label_pairs, start=1):
        predicted_label, sentence_times_ms = classify_sentence(sentence,
                                                               tokenizer,
                                                               model,
                                                               torch_device)
        # compare the prediction with the dataset label
        accuracy_tracker.record(predicted_label, true_label)
        # keep this sentence's time for each phase
        for phase_name in PHASE_NAMES:
            phase_times_ms[phase_name].append(sentence_times_ms[phase_name])
        # show progress every 100 sentences and at the end
        if sentence_number % 100 == 0 or sentence_number == sentence_count:
            print(f"  {sentence_number}/{sentence_count} sentences, "
                  f"accuracy so far {accuracy_tracker.accuracy() * 100:.2f}%")

    return accuracy_tracker, phase_times_ms


def summarize_times(times_ms: List[float]) -> Dict[str, float]:
    """Summarizes one phase's times.

    Args:
        times_ms (list[float]): Times in milliseconds. Must not be empty.

    Returns:
        dict[str, float]: The mean and the 90th percentile (p90), in ms.
            p90 is the time that 90% of sentences finished within.
    """
    # p90 needs at least two values; with one value it is that value
    if len(times_ms) < 2:
        return {"mean_ms": times_ms[0], "p90_ms": times_ms[0]}
    # "inclusive" gives the same p90 as numpy.percentile
    p90_ms = statistics.quantiles(times_ms, n=10, method="inclusive")[8]
    return {"mean_ms": statistics.mean(times_ms), "p90_ms": p90_ms}


def print_report(accuracy_tracker: AccuracyTracker,
                 phase_times_ms: Dict[str, List[float]]) -> None:
    """Prints accuracy and a table of mean and p90 time per phase.

    Args:
        accuracy_tracker (AccuracyTracker): Tracker after the run.
        phase_times_ms (dict[str, list[float]]): Times for each phase.
    """
    # accuracy over every sentence that was run
    print("\n" + "=" * 40)
    print(f"Accuracy: {accuracy_tracker.accuracy() * 100:.2f}% "
          f"({accuracy_tracker.correct}/{accuracy_tracker.total} correct)")
    print("=" * 40)
    # one row per phase
    print(f"{'phase':<10}{'mean ms':>12}{'p90 ms':>12}")
    for phase_name in PHASE_NAMES:
        phase_summary = summarize_times(phase_times_ms[phase_name])
        print(f"{phase_name:<10}{phase_summary['mean_ms']:>12.2f}"
              f"{phase_summary['p90_ms']:>12.2f}")


# script
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DistilBERT SST-2 accuracy and timing.")
    parser.add_argument("--limit", type=int, default=None,
                        help="Use only the first N sentences (default: all 872).")
    parser.add_argument("--warmup", type=int, default=5,
                        help="Untimed runs before measuring (default: 5).")
    args = parser.parse_args()

    # download SST-2 once; later runs reuse the saved file
    sst2_path = download_sst2()
    if sst2_path is None:
        raise SystemExit("No SST-2 file, cannot run.")
    sentences = load_sentences(sst2_path, args.limit)
    print(f"Loaded {len(sentences)} SST-2 sentences.")

    # load the model, run every sentence, then print the results
    sst2_tokenizer, sst2_model, device = load_model(SENTIMENT_MODEL)
    tracker, times = evaluate(sentences, sst2_tokenizer, sst2_model, device, args.warmup)
    print_report(tracker, times)

    # Examples/Uses (run from the repo root)
    # python Script/sst2_eval_script.py --limit 50
    # python Script/sst2_eval_script.py
    # python Script/sst2_eval_script.py --warmup 10
