#!/usr/bin/env python3

import os
import csv
import json
import time
import re
import asyncio
from typing import List, Dict, Any
from dotenv import load_dotenv
from openai import AsyncOpenAI
from collections import defaultdict
from tqdm.asyncio import tqdm

load_dotenv()

API_KEY = os.getenv("E_INFRA_API_TOKEN")
BASE_URL = "https://llm.ai.e-infra.cz/v1/"

if not API_KEY:
    raise ValueError("E_INFRA_API_TOKEN not found in environment variables. Please set it in a .env file.")

client = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL)

MODELS = [
    "gpt-oss-120b", # "mini"
    "kimi-k2.6",    # "thinker"
    "qwen3.5-122b", # "coder" / "agentic"
    "deepseek-v4-pro"
]

# ==========================================
# PROMPTS
# ==========================================

PROMPT_1_ZERO_SHOT = """
You are a master lexicographer. Rate the following word for inclusion in a strict CHINESE ONLY morphological lexicon.
Provide a score from 1 to 10 (1 = absolute noise/garbage/foreign/entire phrase, 10 = core essential vocabulary).
You must output ONLY valid JSON in the following format:
{"score": <int>}
"""

PROMPT_2_FEW_SHOT = """
You are a master lexicographer. Rate the following word for inclusion in a strict CHINESE ONLY morphological lexicon.
Provide a score from 1 to 10 (1 = absolute noise/garbage/foreign/entire phrase, 10 = core essential vocabulary).

Here are examples of perfect scores (10):
- 上稅 (Essential vocabulary)
- 住院部 (Essential noun)
Here are examples of garbage scores (1):
- 公西華 (Proper noun/noise)
- 1,7 (Numbers and punctuation)

You must output ONLY valid JSON in the following format:
{"score": <int>}
"""

PROMPT_3_FEATURES = """
You are a master lexicographer. Rate the following word for inclusion in a strict CHINESE ONLY morphological lexicon.
Provide a score from 1 to 10.
You will be given the word and its extracted statistical features (like frequencies and dictionary presence). Use them to guide your decision.
Output ONLY valid JSON: {"score": <int>}
"""

PROMPT_4_FEW_SHOT_FEATURES = PROMPT_2_FEW_SHOT + """
Additionally, you will be given the word and its extracted statistical features. Use them to guide your decision.
"""

PROMPT_5_BATCH = """
You are a master lexicographer. Rate the following list of words for inclusion in a strict CHINESE ONLY morphological lexicon.
Provide a score from 1 to 10 for each word (1 = absolute noise/garbage/foreign/entire phrase, 10 = core essential vocabulary).

You must output ONLY a valid JSON object. Do not wrap it in markdown. Do not include any explanations.
The JSON object must have a single key "results" containing an array of objects.
Example Format:
{
  "results": [
    {"word": "測試", "score": 10},
    {"word": "1,7", "score": 1}
  ]
}
"""

# ==========================================
# RUNNERS
# ==========================================

sem = asyncio.Semaphore(3) # Limit concurrent requests to 3 to strictly respect the max_parallel_requests limit of 4

def extract_json(raw: str) -> dict:
    """Try json.loads first; if it fails, use regex to find the JSON object."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Fallback: find the first {...} block containing "score"
    match = re.search(r'\{[^{}]*"score"\s*:\s*\d+[^{}]*\}', raw)
    if match:
        return json.loads(match.group())
    raise ValueError(f"No valid JSON found in response ({len(raw)} chars)")

async def query_llm(model: str, system_prompt: str, user_content: str) -> str:
    async with sem:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content}
            ],
            response_format={"type": "json_object"},
            temperature=0.0
        )
        return response.choices[0].message.content

async def run_single_experiment(model: str, word: str, features: dict, prompt_num: int):
    start = time.time()
    try:
        if prompt_num == 1:
            res = await query_llm(model, PROMPT_1_ZERO_SHOT, f"Word: {word}")
        elif prompt_num == 2:
            res = await query_llm(model, PROMPT_2_FEW_SHOT, f"Word: {word}")
        elif prompt_num == 3:
            res = await query_llm(model, PROMPT_3_FEATURES, f"Word: {word}\nFeatures: {json.dumps(features, ensure_ascii=False)}")
        elif prompt_num == 4:
            res = await query_llm(model, PROMPT_4_FEW_SHOT_FEATURES, f"Word: {word}\nFeatures: {json.dumps(features, ensure_ascii=False)}")
            
        data = extract_json(res)
        score = data.get("score")
        tqdm.write(f"[{model} | P{prompt_num}] {word} -> {score}")
        return {"word": word, "model": model, "prompt": f"P{prompt_num}", "llm_score": score, "notes": data.get("notes"), "time": round(time.time() - start, 2)}
    except Exception as e:
        tqdm.write(f"[{model} | P{prompt_num}] {word} -> ERROR: {e}")
        return {"word": word, "model": model, "prompt": f"P{prompt_num}", "llm_score": None, "notes": str(e), "time": round(time.time() - start, 2)}

async def run_batch_experiment(model: str, words: List[str]):
    start = time.time()
    try:
        content = "\n".join([f"- {w}" for w in words])
        res = await query_llm(model, PROMPT_5_BATCH, f"Words to score:\n{content}")
        
        try:
            data = json.loads(res)
        except json.JSONDecodeError:
            if "```json" in res:
                clean_res = res.split("```json")[1].split("```")[0].strip()
                data = json.loads(clean_res)
            else:
                raise
                
        results_array = data.get("results", [])
        
        results = []
        for item in results_array:
            score = item.get("score")
            word = item.get("word")
            tqdm.write(f"[{model} | P5_Batch] {word} -> {score}")
            results.append({"word": word, "model": model, "prompt": "P5_Batch", "llm_score": score, "notes": item.get("notes"), "time": round((time.time() - start)/len(words), 2)})
        return results
    except Exception as e:
        tqdm.write(f"[{model} | P5_Batch] BATCH_ERROR -> {e}")
        return [{"word": "BATCH_ERROR", "model": model, "prompt": "P5_Batch", "llm_score": None, "notes": str(e), "time": round(time.time() - start, 2)}]

async def main():
    import sys
    annotations_path = "data/raw/annotations/gold_standard_scores.csv"
    unified_path = "data/interim/unified_lemmas.tsv"
    out_path = "filtering/ml_scoring/llm_experiment_results.csv"
    
    print("Loading datasets...")
    # Load Gold Data
    gold_data = {}
    with open(annotations_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for _ in range(5): next(reader)
        header = next(reader)
        for row in reader:
            if len(row) < 6: continue
            lemma = row[0].strip()
            if not lemma: continue
            try:
                vik_score = int(row[1].strip())
                gold_data[lemma] = vik_score
            except:
                continue

    # Load Unified Features
    features_dict = {}
    with open(unified_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        for row in reader:
            trad = row.get("traditional", "")
            if trad in gold_data:
                features_dict[trad] = {
                    "in_cedict": bool(row.get('cedict_simplified')),
                    "in_moedict": bool(row.get('moedict_bopomofo')),
                    "intercorp_freq": int(row.get('intercorp_freq') or 0),
                    "leipzig_freq": int(row.get('leipzig_freq') or 0),
                    "length": len(trad)
                }

    target_words = list(gold_data.keys())
    print(f"Loaded {len(target_words)} words to test.")

    all_results = []
    
    for model in MODELS:
        print(f"\n======================================")
        print(f"Running Experiments for {model}...")
        print(f"======================================")
        
        # We will run P1, P3, and P5 to save some time/tokens in this version,
        # but the architecture supports all 5. Let's do P1, P2, P3, P4, P5!
        
        for prompt_num in [1, 2, 3, 4]:
            print(f"  -> Starting Prompt {prompt_num} (Single Word)...")
            tasks = []
            for w in target_words:
                tasks.append(run_single_experiment(model, w, features_dict.get(w, {}), prompt_num))
            
            res = await tqdm.gather(*tasks, desc=f"Prompt {prompt_num}")
            all_results.extend(res)
            
        print(f"  -> Starting Prompt 5 (Batch)...")
        tasks = []
        batch_size = 15
        for i in range(0, len(target_words), batch_size):
            chunk = target_words[i:i+batch_size]
            tasks.append(run_batch_experiment(model, chunk))
        
        res_batches = await tqdm.gather(*tasks, desc="Prompt 5 (Batch)")
        for batch in res_batches:
            all_results.extend(batch)

    # Save to CSV
    print(f"\nWriting results to {out_path}...")
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["word", "model", "prompt", "llm_score", "notes", "time", "vik_gold_score"])
        writer.writeheader()
        for r in all_results:
            row_to_write = r.copy()
            row_to_write["vik_gold_score"] = gold_data.get(r.get("word"), "")
            writer.writerow(row_to_write)
            
    print("Done! You can now analyze the CSV.")

if __name__ == "__main__":
    asyncio.run(main())
