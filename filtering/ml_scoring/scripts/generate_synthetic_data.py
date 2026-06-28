#!/usr/bin/env python3

import os
import csv
import json
import random
import re
import asyncio
from typing import List, Dict, Any
from dotenv import load_dotenv
from openai import AsyncOpenAI
from tqdm import tqdm

# Load environment variables
load_dotenv()

# Initialize OpenAI Async Client
# Pointing to e-INFRA CZ cluster base URL
client = AsyncOpenAI(
    api_key=os.getenv("E_INFRA_API_TOKEN"),
    base_url="https://llm.ai.e-infra.cz/v1/"
)

# Concurrency limiting to respect the maximum parallel requests limit (4)
sem = asyncio.Semaphore(3)

# Batched System Prompt (Prompt 5) - Requests score and is_phrase classification
PROMPT_BATCH = """
You are a master lexicographer. Rate the following list of words for inclusion in a strict CHINESE ONLY morphological lexicon.
Provide a score from 1 to 10 for each word (1 = absolute noise/garbage/foreign/entire phrase/not a word, 10 = core essential vocabulary).
The goal is to include only words that are real so give not real words a low score.

Also, you must identify if each item is a multi-word phrase, an idiom (e.g. chengyu), or a full sentence.
Set "is_phrase" to true if the item is an idiom, chengyu, multi-word phrase, or sentence.
Set "is_phrase" to false if the item is a standard compound word, single character, prefix/suffix, or typical morphological unit.

You must output ONLY a valid JSON object. Do not wrap it in markdown. Do not include any explanations.
The JSON object must have a single key "results" containing an array of objects.
Example Format:
{
  "results": [
    {"word": "測試", "score": 10, "is_phrase": false},
    {"word": "不耻下问", "score": 10, "is_phrase": true},
    {"word": "高雄師範大學", "score": 7, "is_phrase": true}
  ]
}
"""

def clean_and_parse_json(raw: str) -> dict:
    """Cleans and extracts JSON object from response string."""
    raw_clean = raw.strip()
    
    # Strip markdown block formatting if present
    if raw_clean.startswith("```json"):
        raw_clean = raw_clean[7:]
    elif raw_clean.startswith("```"):
        raw_clean = raw_clean[3:]
        
    if raw_clean.endswith("```"):
        raw_clean = raw_clean[:-3]
        
    raw_clean = raw_clean.strip()
    
    # Locate first curly brace and last curly brace to isolate the JSON object
    match = re.search(r'\{.*\}', raw_clean, re.DOTALL)
    if match:
        raw_clean = match.group()
        
    return json.loads(raw_clean)

async def score_batch(words: List[str], retries: int = 3, delay: float = 2.0) -> List[Dict[str, Any]]:
    """Scores a batch of words using deepseek-v4-pro with retries and backoff."""
    user_content = "Words to score:\n" + "\n".join(f"- {w}" for w in words)
    
    for attempt in range(retries):
        try:
            async with sem:
                response = await client.chat.completions.create(
                    model="deepseek-v4-pro",
                    messages=[
                        {"role": "system", "content": PROMPT_BATCH},
                        {"role": "user", "content": user_content}
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.0
                )
                raw = response.choices[0].message.content
                
            data = clean_and_parse_json(raw)
            results = data.get("results", [])
            
            # Map results by word to ensure ordering
            score_map = {}
            for item in results:
                if "word" in item and "score" in item:
                    score_map[item["word"]] = {
                        "score": item["score"],
                        "is_phrase": item.get("is_phrase", False)
                    }
                    
            batch_res = []
            for w in words:
                res_data = score_map.get(w, {"score": None, "is_phrase": None})
                batch_res.append({
                    "word": w,
                    "score": res_data.get("score"),
                    "is_phrase": res_data.get("is_phrase")
                })
            return batch_res
            
        except Exception as e:
            if attempt < retries - 1:
                wait_time = delay * (2 ** attempt)
                tqdm.write(f"Attempt {attempt+1} failed for batch {words[:3]}...: {e}. Retrying in {wait_time:.1f}s...")
                await asyncio.sleep(wait_time)
            else:
                tqdm.write(f"Batch {words[:3]}... failed completely after {retries} attempts. Error: {e}")
                return [{"word": w, "score": None, "is_phrase": None} for w in words]

async def main():
    input_file = "data/interim/unified_lemmas.tsv"
    output_file = "filtering/ml_scoring/synthetic_scores_20k.csv"
    
    print("Loading unified lemmas...")
    if not os.path.exists(input_file):
        raise FileNotFoundError(f"Input file not found: {input_file}")
        
    all_words = []
    with open(input_file, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        for row in reader:
            word = row.get("traditional", "").strip()
            if word:
                all_words.append(word)
                
    # Keep only unique words to prevent redundant calls (preserving order)
    unique_words = list(dict.fromkeys(all_words))
    print(f"Loaded {len(unique_words)} unique lemmas out of {len(all_words)} total rows.")
    
    # Sample 20,000 words randomly (using seed for reproducibility)
    random.seed(42)
    sampled_words = random.sample(unique_words, min(20000, len(unique_words)))
    print(f"Sampled {len(sampled_words)} words for scoring.")
    
    # Load existing progress if file exists and schema matches
    existing_scores = {}
    start_fresh = True
    if os.path.exists(output_file):
        with open(output_file, "r", encoding="utf-8") as f:
            reader_csv = csv.reader(f)
            header = next(reader_csv, None)
            if header and "is_phrase" in header:
                start_fresh = False
                
        if not start_fresh:
            with open(output_file, "r", encoding="utf-8") as f:
                reader_dict = csv.DictReader(f)
                for row in reader_dict:
                    w = row.get("word")
                    s = row.get("score")
                    p = row.get("is_phrase")
                    if w:
                        existing_scores[w] = (s, p)
            print(f"Found existing progress. {len(existing_scores)} words already scored.")
        else:
            print("Existing CSV has outdated schema (missing 'is_phrase'). Starting fresh.")
            
    if start_fresh:
        # Create directories if not existing
        os.makedirs(os.path.dirname(output_file), exist_ok=True)
        # Write header
        with open(output_file, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["word", "score", "is_phrase"])
            
    # Filter out already scored words
    words_to_score = [w for w in sampled_words if w not in existing_scores]
    print(f"Remaining words to score: {len(words_to_score)}")
    
    if not words_to_score:
        print("All words have already been scored. Exiting.")
        return
        
    # Batch size of 15
    batch_size = 15
    batches = [words_to_score[i:i + batch_size] for i in range(0, len(words_to_score), batch_size)]
    
    print(f"Running generator with {len(batches)} batches using deepseek-v4-pro...")
    
    # Run batches sequentially, but inner requests can run concurrently via asyncio.gather and Semaphore
    # This lets us show clean tqdm progress bar while writing to disk incrementally
    pbar = tqdm(total=len(words_to_score), desc="Scoring progress")
    
    # We will dispatch chunks of concurrent batches to not overload task creation
    chunk_size = 6  # 6 batches at a time (6 * 15 = 90 words), controlled by our semaphore of 3
    for i in range(0, len(batches), chunk_size):
        chunk = batches[i:i + chunk_size]
        tasks = [score_batch(batch) for batch in chunk]
        chunk_results = await asyncio.gather(*tasks)
        
        # Write chunk results to disk immediately
        with open(output_file, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            for batch_res in chunk_results:
                for item in batch_res:
                    # convert bool to string 'true' / 'false'
                    is_p_str = ""
                    if item["is_phrase"] is not None:
                        is_p_str = "true" if item["is_phrase"] else "false"
                    writer.writerow([item["word"], item["score"] if item["score"] is not None else "", is_p_str])
                    pbar.update(1)
                    
                    # Print real-time scoring updates above the progress bar
                    if item["score"] is not None:
                        tqdm.write(f"[deepseek-v4-pro] {item['word']} -> score: {item['score']}, is_phrase: {is_p_str}")
                    else:
                        tqdm.write(f"[deepseek-v4-pro] {item['word']} -> FAILED")
                        
    pbar.close()
    print(f"Synthetic data generation complete. Output saved to: {output_file}")

if __name__ == "__main__":
    asyncio.run(main())
