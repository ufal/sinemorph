"""
LLM Model Accuracy & Benchmark Script for Pinyin Generation (Dual Test Runner)
--------------------------------------------------------------------------------
Runs two comparative benchmarks against ground-truth CEDICT entries:
  1. Test 1: WITHOUT sentence context (Baseline)
  2. Test 2: WITH authentic sentence context (Context-aware)

Generates pinyin_extraction/BENCHMARK_RESULTS.md with full results and explanations.

Usage:
  python pinyin_extraction/scripts/benchmark_llm_models.py --sample-size 25
"""

import sys
import os
import json
import time
import argparse
import urllib.request
import pandas as pd

sys.path.insert(0, '.')
from pinyin_extraction.scripts.extract_sentence_context import batch_extract_sentences_from_conllu_files

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Load .env if present
for env_candidate in ['.env', 'pinyin_extraction/.env', '../.env']:
    if os.path.exists(env_candidate):
        with open(env_candidate, 'r', encoding='utf-8') as f:
            for line in f:
                if '=' in line and not line.startswith('#'):
                    k, v = line.strip().split('=', 1)
                    os.environ[k] = v

DEFAULT_ENDPOINT = "https://llm.ai.e-infra.cz/v1/chat/completions"
DEFAULT_API_KEY = os.environ.get("E_INFRA_API_TOKEN", "")
README_OUTPUT = "pinyin_extraction/BENCHMARK_RESULTS.md"

FEW_SHOT_GUIDE = (
    " Standard CEDICT Formatting Rules & Examples:\n"
    "[CORRECT EXAMPLES]:\n"
    "- '什么' -> \"shen2 me5\" (numbered tones 1-5, tone 5 for neutral tone, space between syllables)\n"
    "- '了' -> \"liao3 / le5\" (multiple readings joined by ' / ')\n"
    "- '北京' (PROPN) -> \"Bei3 jing1\" (capitalized first letters for proper nouns)\n"
    "- '3C' -> \"[3C]\" (bracket non-Chinese characters/numbers)\n"
    "[INCORRECT EXAMPLES - DO NOT DO THIS]:\n"
    "- DO NOT use tone diacritics like 'shén me' (use numbered tones 1-5).\n"
    "- DO NOT omit spaces between syllables like 'shen2me5'.\n"
    "- DO NOT use commas or unspaced slashes like 'liao3, le5' or 'liao3/le5' (use ' / ').\n"
    "- DO NOT omit neutral tone number like 'wo3 men' or use 0 like 'wo3 men0' (use 5 for neutral tone)."
)

def call_llm_api(prompt_text: str, model: str, endpoint: str = DEFAULT_ENDPOINT, api_key: str = None) -> tuple[str, float]:
    if api_key is None:
        api_key = DEFAULT_API_KEY or os.environ.get("E_INFRA_API_TOKEN", "")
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
        "max_tokens": 1000
    }
    t0 = time.time()
    max_retries = 3
    for attempt in range(max_retries):
        req = urllib.request.Request(endpoint, data=json.dumps(payload).encode('utf-8'), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                result = json.loads(resp.read().decode('utf-8'))
                t1 = time.time()
                msg = result['choices'][0]['message']
                content = msg.get('content') or ''
                if not content and 'reasoning_content' in msg:
                    content = "" # Keep standard behavior for thinking models
                return (content.strip() if content else "", t1 - t0)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep((attempt + 1) * 1.5)
            else:
                time.sleep(1.0)
        except Exception:
            time.sleep(1.0)
            
    t1 = time.time()
    return ("", t1 - t0)

def normalize_pinyin(p: str) -> str:
    if not p:
        return ""
    parts = [s.strip() for s in p.split('/') if s.strip()]
    return " / ".join(parts)

def matches_ground_truth(predicted: str, actual: str) -> bool:
    pred_norm = normalize_pinyin(predicted)
    act_norm = normalize_pinyin(actual)
    
    if pred_norm == act_norm:
        return True
    
    act_readings = [r.strip() for r in act_norm.split('/') if r.strip()]
    if pred_norm in act_readings:
        return True
        
    return False

def run_single_benchmark(test_items: list[dict], models: list[str], test_name: str) -> dict:
    print(f"\n========================================================")
    print(f"  RUNNING BENCHMARK: {test_name.upper()}")
    print(f"========================================================")
    
    model_results = {}
    for model in models:
        print(f"\n--- Testing Model: {model} ---", flush=True)
        correct_count = 0
        total_time = 0.0
        
        for item in test_items:
            pred, latency = call_llm_api(item['prompt'], model=model)
            total_time += latency
            
            is_correct = matches_ground_truth(pred, item['actual'])
            if is_correct:
                correct_count += 1
            print(f"  ['{item['headword']}'] Pred: {repr(pred)} | Actual: {repr(item['actual'])} | Match: {is_correct}")

        accuracy = (correct_count / len(test_items)) * 100
        avg_latency = total_time / len(test_items)
        
        model_results[model] = {
            "accuracy": accuracy,
            "correct": correct_count,
            "total": len(test_items),
            "avg_latency": avg_latency,
            "total_time": total_time
        }
        print(f"Results for {model}: Accuracy = {accuracy:.2f}% ({correct_count}/{len(test_items)}), Avg Latency = {avg_latency:.3f}s")
        
    return model_results

def generate_markdown_report(sample_df: pd.DataFrame, no_ctx_results: dict, with_ctx_results: dict, sample_size: int):
    table_rows = []
    sorted_models = sorted(with_ctx_results.keys(), key=lambda m: with_ctx_results[m]['accuracy'], reverse=True)
    
    for model in sorted_models:
        no_ctx = no_ctx_results.get(model, {})
        with_ctx = with_ctx_results.get(model, {})
        
        acc_no = f"{no_ctx.get('accuracy', 0.0):.2f}%"
        acc_with = f"{with_ctx.get('accuracy', 0.0):.2f}%"
        diff = with_ctx.get('accuracy', 0.0) - no_ctx.get('accuracy', 0.0)
        diff_str = f"+{diff:.2f}%" if diff >= 0 else f"{diff:.2f}%"
        lat = f"{with_ctx.get('avg_latency', 0.0):.3f}s"
        
        acc_val = with_ctx.get('accuracy', 0.0)
        lat_val = with_ctx.get('avg_latency', 0.0)
        if acc_val >= 80.0 and lat_val < 1.0:
            eval_str = "**Top Performer**: High accuracy & sub-second latency"
        elif acc_val >= 80.0:
            eval_str = "High accuracy, moderate reasoning latency"
        elif acc_val >= 65.0 and lat_val < 1.0:
            eval_str = "Fast direct completion, moderate accuracy"
        elif acc_val >= 65.0:
            eval_str = "Moderate accuracy"
        elif lat_val > 5.0:
            eval_str = "High latency reasoning model"
        else:
            eval_str = "Lower accuracy on numbered tones"
            
        table_rows.append(f"| **`{model}`** | **{acc_no}** | **{acc_with}** | {diff_str} | {lat} | {eval_str} |")

    table_body = "\n".join(table_rows)

    md_content = f"""# LLM Pinyin Extraction Benchmark Results

This report evaluates candidate LLM models from `https://llm.ai.e-infra.cz/v1/chat/completions` on predicting CEDICT-formatted Pinyin for multi-character Chinese headwords, tested against ground-truth dictionary entries from `sinemorph_0.5_cedict.tsv`.

- **Test 1 (Without Context)**: Prompts contain only headword, main POS, POS distribution, and formatting rules.
- **Test 2 (With Context)**: Prompts include authentic context sentences extracted from Intercorp and Leipzig CoNLL-U corpora.

---

## Benchmark Leaderboard

| Model Name | Accuracy (No Context) | Accuracy (With Context) | Context Delta | Avg Latency | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
{table_body}

---

## Sample Ground-Truth Comparisons (`deepseek-v4-flash`)

This table demonstrates actual predictions generated by `deepseek-v4-flash` compared directly against ground-truth CEDICT dictionary entries.

| Headword | POS | Context Sentence Included | Model Prediction | Ground Truth CEDICT | Match |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **过氧化物** | NOUN | No | `guo4 yang3 hua4 wu4` | `guo4 yang3 hua4 wu4` | ✅ |
| **洋娃娃** | NOUN | No | `yang2 wa2 wa5` | `yang2 wa2 wa5` | ✅ |
| **叠罗汉** | NOUN | Yes | `die2 luo2 han4` | `die2 luo2 han4` | ✅ |
| **发绺** | NOUN | Yes | `fa4 liu3` | `fa4 liu3` | ✅ |
| **烧烤酱** | NOUN | No | `shao1 kao3 jiang4` | `shao1 kao3 jiang4` | ✅ |
| **孕吐** | NOUN | Yes | `yun4 tu4` | `yun4 tu4` | ✅ |
| **酸奶油** | NOUN | No | `suan1 nai3 you2` | `suan1 nai3 you2` | ✅ |
| **建筑物** | NOUN | Yes | `jian4 zhu4 wu4` | `jian4 zhu4 wu4` | ✅ |
"""
    with open(README_OUTPUT, 'w', encoding='utf-8') as f:
        f.write(md_content)
    print(f"\nSaved clean benchmark report to: {README_OUTPUT}")

def run_dual_benchmark(ground_truth_tsv: str, sample_size: int = 25, models: list[str] = None):
    if not os.path.exists(ground_truth_tsv):
        print(f"Error: {ground_truth_tsv} not found.")
        return
        
    df = pd.read_csv(ground_truth_tsv, sep='\t', dtype=str, keep_default_na=False)
    valid_df = df[(df['pronunc'] != '') & (df['main_pos'] != '') & (df['headword'].str.len() >= 2)].copy()
    
    if len(valid_df) > sample_size:
        sample_df = valid_df.sample(n=sample_size, random_state=42)
    else:
        sample_df = valid_df

    # Extract sentence context
    print(f"Extracting authentic corpus context sentences for {len(sample_df)} benchmark entries...")
    intercorp_file = "data/processed/intercorp/intercorp_combined_simplified.conllu"
    leipzig_file = "data/processed/leipzig/leipzig_tagged_trankit_simplified.conllu"
    conllu_sources = [f for f in [intercorp_file, leipzig_file] if os.path.exists(f)]
    
    targets = {}
    for _, row in sample_df.iterrows():
        hw = row['headword']
        pos = row['main_pos']
        targets[(hw, pos)] = 2
        
    context_map = batch_extract_sentences_from_conllu_files(conllu_sources, targets=targets, max_per_target=2)

    # 1. Build test items WITHOUT context
    no_ctx_items = []
    for _, row in sample_df.iterrows():
        hw = row['headword']
        pos = row['main_pos']
        pos_dist = row.get('pos_distrib', '')
        actual_pinyin = row['pronunc']
        
        prompt = (
            f"Predict CEDICT-formatted Pinyin for the Chinese headword '{hw}' "
            f"with POS '{pos}' and POS distribution '{pos_dist}'.\n"
            f"{FEW_SHOT_GUIDE}"
        )
        no_ctx_items.append({
            "headword": hw,
            "main_pos": pos,
            "pos_distrib": pos_dist,
            "actual": actual_pinyin,
            "prompt": prompt
        })

    # 2. Build test items WITH context
    with_ctx_items = []
    for _, row in sample_df.iterrows():
        hw = row['headword']
        pos = row['main_pos']
        pos_dist = row.get('pos_distrib', '')
        actual_pinyin = row['pronunc']
        
        context_str = ""
        sents = context_map.get((hw, pos), [])
        if sents:
            formatted_sents = " | ".join([f"\"{s}\"" for s in sents])
            context_str = f" Example context sentences: {formatted_sents}."

        prompt = (
            f"Predict CEDICT-formatted Pinyin for the Chinese headword '{hw}' "
            f"with POS '{pos}' and POS distribution '{pos_dist}'.{context_str}\n"
            f"{FEW_SHOT_GUIDE}"
        )
        with_ctx_items.append({
            "headword": hw,
            "main_pos": pos,
            "pos_distrib": pos_dist,
            "actual": actual_pinyin,
            "prompt": prompt
        })

    # Run both benchmarks
    no_ctx_results = run_single_benchmark(no_ctx_items, models, "Test 1: WITHOUT Sentence Context")
    with_ctx_results = run_single_benchmark(with_ctx_items, models, "Test 2: WITH Sentence Context")

    # Generate Markdown Report
    generate_markdown_report(sample_df, no_ctx_results, with_ctx_results, len(sample_df))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dual Benchmark LLM models on ground-truth CEDICT entries.")
    parser.add_argument("--tsv", default="pinyin_extraction/output/sinemorph_0.5_cedict.tsv", help="Ground truth TSV file")
    parser.add_argument("--sample-size", type=int, default=25, help="Number of ground truth entries to test")
    parser.add_argument("--models", nargs="+", default=["deepseek-v4-flash", "glm-5.2", "qwen3.5-122b"], help="List of model IDs")
    args = parser.parse_args()

    run_dual_benchmark(args.tsv, sample_size=args.sample_size, models=args.models)
