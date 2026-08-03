"""
Sample Script: LLM API Pinyin Predictor
--------------------------------------
Demonstrates how to process exported LLM prompt payloads (pinyin_extraction/output/llm_prompts.jsonl)
using an LLM API (e.g., OpenAI GPT-4o, Anthropic, Gemini, or local Ollama/vLLM)
and update the final Sinemorph TSV dataset.

Usage:
  python pinyin_extraction/scripts/run_llm_api_sample.py --dry-run
  python pinyin_extraction/scripts/run_llm_api_sample.py --api-key YOUR_API_KEY --provider openai
"""

import sys
import os
import json
import csv
import argparse
import pandas as pd

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

def call_llm_api(prompt_text: str, provider: str = "openai", api_key: str = None) -> str:
    """
    Sample API wrapper function.
    Supports OpenAI API out of the box using urllib (no heavy external dependencies required).
    """
    if not api_key:
        api_key = os.environ.get("OPENAI_API_KEY", "")

    if provider == "openai" and api_key:
        import urllib.request
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}"
        }
        payload = {
            "model": "gpt-4o-mini",
            "messages": [
                {"role": "system", "content": "You are a professional Chinese linguist. Output ONLY the CEDICT-formatted Pinyin string (numbered tones 1-5, neutral tone 5, space-separated syllables). Do not add explanations."},
                {"role": "user", "content": prompt_text}
            ],
            "temperature": 0.1
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers=headers)
        try:
            with urllib.request.urlopen(req) as resp:
                result = json.loads(resp.read().decode('utf-8'))
                return result['choices'][0]['message']['content'].strip()
        except Exception as e:
            print(f"API Call Warning: {e}")
            return ""
            
    elif provider == "ollama":
        # Sample call for local Ollama server running at http://localhost:11434
        import urllib.request
        url = "http://localhost:11434/api/generate"
        payload = {
            "model": "qwen2.5-coder",
            "prompt": prompt_text,
            "stream": False
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as resp:
                result = json.loads(resp.read().decode('utf-8'))
                return result.get('response', '').strip()
        except Exception as e:
            print(f"Ollama Call Warning: {e}")
            return ""

    return ""

def process_llm_prompts(
    prompts_file: str,
    dataset_file: str,
    output_file: str,
    provider: str = "openai",
    api_key: str = None,
    dry_run: bool = True,
    max_samples: int = 5
):
    print(f"=== LLM Batch Processor Sample ({'DRY RUN' if dry_run else 'LIVE RUN'}) ===")
    print(f"Reading prompt payloads: {prompts_file}")
    
    if not os.path.exists(prompts_file):
        print(f"Error: {prompts_file} not found. Run 'make llm' first.")
        return

    with open(prompts_file, 'r', encoding='utf-8') as f:
        prompts = [json.loads(line) for line in f if line.strip()]

    print(f"Total LLM prompt payloads loaded: {len(prompts)}")
    
    df = pd.read_csv(dataset_file, sep='\t', dtype=str, keep_default_na=False)
    
    processed_count = 0
    predictions = {}

    limit = max_samples if dry_run else len(prompts)
    
    print(f"\nProcessing up to {limit} entries...\n")
    for item in prompts[:limit]:
        hw = item['headword']
        prompt = item['prompt']
        
        if dry_run:
            print(f"[Sample {processed_count+1}] Headword: '{hw}' (POS: {item['main_pos']})")
            print(f"  Prompt: {prompt}")
            print(f"  Mock Response: simulated_pinyin_reading")
            print("-" * 50)
            predictions[hw] = "simulated_pinyin_reading"
        else:
            resp = call_llm_api(prompt, provider=provider, api_key=api_key)
            if resp:
                print(f"Updated '{hw}' -> '{resp}'")
                predictions[hw] = resp
        
        processed_count += 1

    if not dry_run and predictions:
        print(f"\nMerging {len(predictions)} LLM predictions into {output_file}...")
        df['pronunc'] = df.apply(lambda row: predictions.get(row['headword'], row['pronunc']), axis=1)
        df.to_csv(output_file, sep='\t', index=False)
        print("Updated dataset saved successfully.")

    print("\nSample LLM batch process finished.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sample LLM batch inference script.")
    parser.add_argument("--prompts", default="pinyin_extraction/output/llm_prompts.jsonl", help="Path to llm_prompts.jsonl")
    parser.add_argument("--dataset", default="pinyin_extraction/output/sinemorph_0.6_final.tsv", help="Path to target TSV")
    parser.add_argument("--output", default="pinyin_extraction/output/sinemorph_0.6_final.tsv", help="Path to output TSV")
    parser.add_argument("--provider", default="openai", choices=["openai", "ollama"], help="LLM Provider")
    parser.add_argument("--api-key", default=None, help="LLM API Key")
    parser.add_argument("--dry-run", action="store_true", default=False, help="Run dry run sample mode")
    parser.add_argument("--max-samples", type=int, default=5, help="Number of samples to run in dry run mode")
    args = parser.parse_args()

    process_llm_prompts(
        args.prompts,
        args.dataset,
        args.output,
        provider=args.provider,
        api_key=args.api_key,
        dry_run=args.dry_run,
        max_samples=args.max_samples
    )
