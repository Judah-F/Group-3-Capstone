"""


A script that will run the distilBERT model and output various metrics based on the given input.


Before running script you should create a venv and then...
Install:
    pip install torch transformers pyarrow


Loads DistilBERT and produces several outputs for each prompt typed in the terminal:
  1. Tokenization stats   (token count, tokens)
  2. Sentiment            (DistilBERT fine-tuned on SST-2)
  3. Fill-mask            (only if the prompt contains the literal text [MASK])
  4. Embedding summary    (mean-pooled sentence vector from base DistilBERT)
  5. Latency per task     (milliseconds)


On startup the SST-2 validation set (GLUE) is downloaded directly from Hugging Face
(a single small parquet file, cached next to this script)


"""
import pyarrow.parquet as pq #Used with Accuracy_Tracker

import os
import shutil
import time
import urllib.request
import torch

from transformers import AutoModel
from transformers import AutoTokenizer
from transformers import pipeline
from AccuracyTracker import AccuracyTracker


BASE_MODEL = "distilbert-base-uncased"
SENTIMENT_MODEL = "distilbert-base-uncased-finetuned-sst-2-english"
MAX_LENGTH = 512


# ---- SST-2 settings -------------------------------------------------------
# GLUE SST-2 validation split (872 labeled sentences, ~72 KB parquet file).
SST2_URL = (
    "https://huggingface.co/datasets/nyu-mll/glue/resolve/main/"
    "sst2/validation-00000-of-00001.parquet"
)
SST2_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sst2_validation.parquet")
SST2_EXPECTED_ROWS = 872




def load_models():
    device = 0 if torch.cuda.is_available() else -1
    torch_device = torch.device("cuda" if device == 0 else "cpu")
    print(f"Using device: {torch_device}")


    print("Loading tokenizer and base model...")
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    base_model = AutoModel.from_pretrained(BASE_MODEL).to(torch_device)
    base_model.eval()


    print("Loading sentiment model...")
    sentiment = pipeline(
        "sentiment-analysis",
        model=SENTIMENT_MODEL,
        device=device,
        truncation=True,
        max_length=MAX_LENGTH,
    )


    print("Loading fill-mask model...")
    fill_mask = pipeline(
        "fill-mask",
        model=BASE_MODEL,
        device=device,
        top_k=3,
    )


    return tokenizer, base_model, torch_device, sentiment, fill_mask




def download_sst2():
    """Download the SST-2 validation parquet (once) and return its path, or None on failure."""
    if os.path.exists(SST2_PATH) and os.path.getsize(SST2_PATH) > 0:
        print(f"SST-2 file already present ({SST2_PATH}), skipping download.")
        return SST2_PATH


    print("Downloading SST-2 validation set from Hugging Face...")
    tmp_path = SST2_PATH + ".part"
    try:
        req = urllib.request.Request(SST2_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(tmp_path, "wb") as f:
            shutil.copyfileobj(resp, f)
        os.replace(tmp_path, SST2_PATH)
        print("SST-2 download complete.")
        return SST2_PATH
    except Exception as e:
        print(f"SST-2 download failed: {e}")
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        return None




def timed(fn, *args, **kwargs):
    """Run fn and return (result, elapsed_ms)."""
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, (time.perf_counter() - start) * 1000




def get_embedding(text, tokenizer, model, device):
    """Mean-pooled sentence embedding from the last hidden state."""
    inputs = tokenizer(
        text, return_tensors="pt", truncation=True, max_length=MAX_LENGTH
    ).to(device)
    with torch.no_grad():
        outputs = model(**inputs)
    hidden = outputs.last_hidden_state
    mask = inputs["attention_mask"].unsqueeze(-1)
    pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)
    return pooled.squeeze(0).cpu()




def run_prompt(text, tokenizer, model, device, sentiment, fill_mask):
    """Run every task on one prompt and print the results."""
    print()


    # 1. Tokenization
    tokens, t_tok = timed(tokenizer.tokenize, text)
    truncated = len(tokens) > MAX_LENGTH - 2
    shown = tokens[:20]
    suffix = " ..." if len(tokens) > 20 else ""
    print(f"[Tokens]     {len(tokens)} tokens{' (will be truncated)' if truncated else ''}")
    print(f"             {shown}{suffix}")
    print(f"             latency: {t_tok:.2f} ms")


    # 2. Sentiment
    result, t_sent = timed(sentiment, text)
    label = result[0]["label"]
    score = result[0]["score"]
    print(f"[Sentiment]  {label} (confidence {score:.4f})")
    print(f"             latency: {t_sent:.2f} ms")


    # 3. Fill-mask (only when [MASK] is in the prompt)
    if "[MASK]" in text.upper():
        # Normalize to the exact token the tokenizer expects
        masked_text = text.replace("[mask]", "[MASK]").replace("[Mask]", "[MASK]")
        try:
            preds, t_mask = timed(fill_mask, masked_text)
            # Multiple masks return a list of lists; single mask returns a list
            if preds and isinstance(preds[0], list):
                for i, mask_preds in enumerate(preds, start=1):
                    print(f"[Fill-mask]  mask #{i}:")
                    for p in mask_preds:
                        print(f"             {p['token_str']:<15} {p['score']:.4f}")
            else:
                print("[Fill-mask] top predictions:")
                for p in preds:
                    print(f"             {p['token_str']:<15} {p['score']:.4f}")
            print(f"             latency: {t_mask:.2f} ms")
        except Exception as e:
            print(f"[Fill-mask]  failed: {e}")
    else:
        print("[Fill-mask]  skipped (include [MASK] in your prompt to use this, "
              "e.g. 'The capital of France is [MASK].')")


    # 4. Embedding
    emb, t_emb = timed(get_embedding, text, tokenizer, model, device)
    print(f"[Embedding]  dim={emb.shape[0]}, L2 norm={emb.norm().item():.4f}")
    print(f"             first 5 values: {[round(v, 4) for v in emb[:5].tolist()]}")
    print(f"             latency: {t_emb:.2f} ms")
    print()




def main():
    tokenizer, model, device, sentiment, fill_mask = load_models()


    # Download SST-2 on startup (cached after the first run) and confirm it's valid.
    download_sst2()


    print("\n" + "=" * 60)
    print("DistilBERT test chat. Type EXIT to quit.")
    print("Include [MASK] in a prompt to see fill in the blank output.")
    print("=" * 60)


    while True:
        try:
            text = input("\nPrompt> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break


        if text.upper() == "EXIT":
            print("Exiting.")
            break
        if not text:
            continue


        run_prompt(text, tokenizer, model, device, sentiment, fill_mask)




if __name__ == "__main__":
    main()
