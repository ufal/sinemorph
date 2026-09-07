"""
LLM API Pinyin Predictor
------------------------
Processes exported LLM prompt payloads (pinyin_extraction/output/llm_prompts.jsonl)
using an OpenAI-compatible API endpoint (e.g. e-infra vLLM, OpenAI, Ollama)
with multithreading, response caching, and automated dataset merging.

Usage:
  # Test 5 sample entries in dry-run mode:
  python pinyin_extraction/scripts/run_llm_api_sample.py --dry-run --max-samples 5

  # Run full 6,616 batch inference using e-infra Qwen3.5-122b:
  python pinyin_extraction/scripts/run_llm_api_sample.py --api-key sk-00ef62621e5d4d028b63130760f40a88 --model qwen3.5-122b --workers 20
"""

import sys
import os
import json
import csv
import time
import argparse
import urllib.request
import concurrent.futures
import pandas as pd

from opencc import OpenCC
from tone_converter import clean_pinyin_formatting

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Load .env if present
env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", ".env")
if os.path.exists(env_path):
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                k, v = line.strip().split('=', 1)
                os.environ[k] = v

DEFAULT_ENDPOINT = "https://llm.ai.e-infra.cz/v1/chat/completions"
DEFAULT_MODEL = "glm-5.3"
DEFAULT_API_KEY = os.environ.get("E_INFRA_API_TOKEN", "")
CACHE_FILE = "output/llm_predictions_cache.json" if os.path.exists("output") else "pinyin_extraction/output/llm_predictions_cache.json"

def call_llm_api(prompt_text: str, endpoint: str, model: str, api_key: str) -> str:
    """
    Call OpenAI-compatible chat completions API using built-in urllib.
    Includes exponential backoff retry logic for HTTP 429 rate limits.
    """
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system", 
                "content": "You are a professional Chinese linguist. Output ONLY the exact CEDICT-formatted Pinyin string (numbered tones 1-5, neutral tone 5, space-separated syllables). Do not add explanations or extra punctuation."
            },
            {"role": "user", "content": prompt_text}
        ],
        "temperature": 0.0,
        "max_tokens": 600
    }
    
    max_retries = 5
    for attempt in range(max_retries):
        req = urllib.request.Request(endpoint, data=json.dumps(payload).encode('utf-8'), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read().decode('utf-8'))
                content = result['choices'][0]['message']['content']
                return content.strip() if content else ""
        except urllib.error.HTTPError as e:
            if e.code == 429: # Too Many Requests
                sleep_time = (attempt + 1) * 1.5
                time.sleep(sleep_time)
            else:
                print(f"API HTTP Error {e.code} ({model}): {e}")
                time.sleep(1.0)
        except Exception as e:
            print(f"API Error ({model}): {e}")
            time.sleep(1.0)
            
    return ""

def load_cache() -> dict:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_cache(cache_data: dict):
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, 'w', encoding='utf-8') as f:
        json.dump(cache_data, f, ensure_ascii=False, indent=2)

def process_llm_prompts(
    prompts_file: str,
    dataset_file: str,
    output_file: str,
    endpoint: str = DEFAULT_ENDPOINT,
    model: str = DEFAULT_MODEL,
    api_key: str = DEFAULT_API_KEY,
    workers: int = 8,
    dry_run: bool = False,
    max_samples: int = None,
    force_recompute: bool = False,
    filter_file: str = None
):
    if not os.path.exists(prompts_file):
        print(f"Error: {prompts_file} not found. Please run 'make llm' first.", flush=True)
        return

    with open(prompts_file, 'r', encoding='utf-8') as f:
        prompts = [json.loads(line) for line in f if line.strip()]

    print(f"Loaded {len(prompts)} total prompt payloads.", flush=True)
    
    if filter_file and os.path.exists(filter_file):
        with open(filter_file, 'r', encoding='utf-8') as f:
            allowed_words = set(line.strip() for line in f if line.strip())
        prompts = [p for p in prompts if p['headword'] in allowed_words]
        print(f"Filtered to {len(prompts)} prompts matching {filter_file}", flush=True)

    if force_recompute:
        print("[FORCE RECOMPUTE] Clearing existing cache to re-predict all headwords from scratch.", flush=True)
        predictions = {}
    else:
        predictions = load_cache()
        print(f"Loaded {len(predictions)} cached predictions from {CACHE_FILE}", flush=True)

    target_prompts = prompts[:max_samples] if max_samples else prompts

    # Filter prompts that are not yet in predictions cache
    unprocessed = [p for p in target_prompts if p['headword'] not in predictions]
    print(f"Remaining entries to process: {len(unprocessed)}", flush=True)

    if dry_run:
        print(f"\n[DRY RUN MODE] Simulating first {min(max_samples, len(target_prompts))} entries:\n")
        for i, item in enumerate(target_prompts[:max_samples], 1):
            hw = item['headword']
            prompt = item['prompt']
            print(f"[{i}] Headword: '{hw}' (POS: {item['main_pos']})")
            print(f"    Prompt Payload:\n{prompt}")
            print(f"    Simulated Pinyin Response: 'dou1 shi4'")
            print("-" * 60)
            predictions[hw] = "simulated_pinyin_reading"
    else:
        if unprocessed:
            t0 = time.time()
            completed = 0
            total_unprocessed = len(unprocessed)
            print(f"\nLaunching {workers} parallel worker threads...")

            def worker_task(item):
                hw = item['headword']
                prompt = item['prompt']
                resp = call_llm_api(prompt, endpoint=endpoint, model=model, api_key=api_key)
                return hw, resp

            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
                futures = [executor.submit(worker_task, item) for item in unprocessed]
                for future in concurrent.futures.as_completed(futures):
                    hw, resp = future.result()
                    completed += 1
                    if resp:
                        predictions[hw] = resp

                    if completed % 100 == 0 or completed == total_unprocessed:
                        pct = (completed / total_unprocessed) * 100
                        elapsed = time.time() - t0
                        speed = completed / elapsed if elapsed > 0 else 0
                        print(f"Progress: {completed}/{total_unprocessed} ({pct:.1f}%) | {speed:.1f} items/sec", flush=True)
                        save_cache(predictions)

            t1 = time.time()
            print(f"\nFinished batch processing in {t1-t0:.2f} seconds!")
            save_cache(predictions)

    if not dry_run and predictions:
        print(f"\nMerging {len(predictions)} LLM predictions into {output_file}...")
        df = pd.read_csv(dataset_file, sep='\t', dtype=str, keep_default_na=False)
        def format_llm_pred(row):
            hw = row['headword']
            pred = predictions.get(hw, row['pronunc'])
            return clean_pinyin_formatting(pred, hw)

        df['pronunc'] = df.apply(format_llm_pred, axis=1)
        df.to_csv(output_file, sep='\t', index=False)
        print(f"Updated dataset successfully saved to: {output_file}")

        # Summary stats
        filled_count = (df['pronunc'] != '').sum()
        total_count = len(df)
        print(f"\n--- Final Dataset Summary ---")
        print(f"Total Headwords:           {total_count}")
        print(f"Filled Pinyin Readings:     {filled_count} ({filled_count/total_count*100:.2f}%)")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LLM batch inference script.")
    parser.add_argument("--prompts", default="pinyin_extraction/output/llm_prompts.jsonl", help="Path to llm_prompts.jsonl")
    parser.add_argument("--dataset", default="pinyin_extraction/output/sinemorph_0.6_final.tsv", help="Path to target TSV")
    parser.add_argument("--output", default="pinyin_extraction/output/sinemorph_0.6_final.tsv", help="Path to output TSV")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="OpenAI-compatible API endpoint URL")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model ID")
    parser.add_argument("--api-key", default=DEFAULT_API_KEY, help="API Key")
    parser.add_argument("--workers", type=int, default=8, help="Number of parallel worker threads")
    parser.add_argument("--dry-run", action="store_true", default=False, help="Run dry run sample mode")
    parser.add_argument("--max-samples", type=int, default=None, help="Number of samples to process (default: all)")
    parser.add_argument("--force-recompute", action="store_true", default=False, help="Clear cache and recompute prompts")
    parser.add_argument("--filter-file", default=None, help="Path to plain text file containing allowed headwords")
    args = parser.parse_args()

    process_llm_prompts(
        args.prompts,
        args.dataset,
        args.output,
        endpoint=args.endpoint,
        model=args.model,
        api_key=args.api_key,
        workers=args.workers,
        dry_run=args.dry_run,
        max_samples=args.max_samples,
        force_recompute=args.force_recompute,
        filter_file=args.filter_file
    )
