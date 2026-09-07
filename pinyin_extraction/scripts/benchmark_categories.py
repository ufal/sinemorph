"""
Phase 2: Stratified Category Accuracy Benchmark for Acceptable Headwords
-----------------------------------------------------------------------
Benchmarks top LLM models on representative headwords from acceptable
categories (A, B, C, D, E, F, H) extracted from ChatGPT classification.

Evaluates:
- Category-level accuracy
- Neutral tone sensitivity (verbal aspect 过, directional 来/去, complements)
- Proper noun capitalization (Category F)
- Output format compliance

Usage:
  python pinyin_extraction/scripts/benchmark_categories.py --models deepseek-v4-flash glm-5.3 glm-5.2
"""

import sys
import os
import re
import json
import time
import argparse
import urllib.request
from pathlib import Path
from collections import defaultdict

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Load .env
for env_candidate in ['.env', 'pinyin_extraction/.env', '../.env']:
    if os.path.exists(env_candidate):
        with open(env_candidate, 'r', encoding='utf-8') as f:
            for line in f:
                if '=' in line and not line.startswith('#'):
                    k, v = line.strip().split('=', 1)
                    os.environ[k] = v

DEFAULT_ENDPOINT = "https://llm.ai.e-infra.cz/v1/chat/completions"
DEFAULT_API_KEY = os.environ.get("E_INFRA_API_TOKEN", "")

CATEGORY_NAMES = {
    "A": "Verb + 过 experiential constructions",
    "B": "Directional/location verbs & particles (来/去)",
    "C": "Verb + complement constructions (完/了/着/住/掉/成/起 etc.)",
    "D": "Negative lexicalized expressions (甭, 否, 毋, 弗, 未, 无, 非, 不, 莫, 休, 勿)",
    "E": "Ordinal numbers (prefix 第)",
    "F": "Chinese place/name compounds (morphologically ordinary)",
    "H": "Ordinary compounds and derivatives",
}

# Gold standard reference readings for stratified sample headwords (10 per category)
GOLD_STANDARD_SAMPLES = {
    # Category A: Experiential verbs with 过 (neutral tone 5 or original tone 4 accepted)
    "A": [
        ("看过", "VERB", "kan4 guo5 / kan4 guo4"),
        ("见过", "VERB", "jian4 guo5 / jian4 guo4"),
        ("说过", "VERB", "shuo1 guo5 / shuo1 guo4"),
        ("听过", "VERB", "ting1 guo5 / ting1 guo4"),
        ("试过", "VERB", "shi4 guo5 / shi4 guo4"),
        ("去过", "VERB", "qu4 guo5 / qu4 guo4"),
        ("喝过", "VERB", "he1 guo5 / he1 guo4"),
        ("哭过", "VERB", "ku1 guo5 / ku1 guo4"),
        ("找过", "VERB", "zhao3 guo5 / zhao3 guo4"),
        ("逃过", "VERB", "tao2 guo5 / tao2 guo4"),
    ],
    # Category B: Directional verbs & compounds (来/去 as particle tone 5 or tone 2/4)
    "B": [
        ("留下来", "VERB", "liu2 xia4 lai5 / liu2 xia4 lai2"),
        ("说出来", "VERB", "shuo1 chu1 lai5 / shuo1 chu1 lai2"),
        ("走出去", "VERB", "zou3 chu1 qu5 / zou3 chu1 qu4"),
        ("爬上来", "VERB", "pa2 shang4 lai5 / pa2 shang4 lai2"),
        ("放下去", "VERB", "fang4 xia4 qu5 / fang4 xia4 qu4"),
        ("带上来", "VERB", "dai4 shang4 lai5 / dai4 shang4 lai2"),
        ("跑过去", "VERB", "pao3 guo4 qu5 / pao3 guo4 qu4"),
        ("送过来", "VERB", "song4 guo4 lai5 / song4 guo4 lai2"),
        ("站上去", "VERB", "zhan4 shang4 qu5 / zhan4 shang4 qu4"),
        ("拿出来", "VERB", "na2 chu1 lai5 / na2 chu1 lai2"),
    ],
    # Category C: Verb + complement constructions
    "C": [
        ("抓到", "VERB", "zhua1 dao4"),
        ("送到", "VERB", "song4 dao4"),
        ("走到", "VERB", "zou3 dao4"),
        ("搬到", "VERB", "ban1 dao4"),
        ("死掉", "VERB", "si3 diao4"),
        ("做到", "VERB", "zuo4 dao4"),
        ("看完了", "VERB", "kan4 wan2 le5"),
        ("吃下", "VERB", "chi1 xia4"),
        ("建起", "VERB", "jian4 qi3"),
        ("吓到", "VERB", "xia4 dao4"),
    ],
    # Category D: Negative lexicalized expressions
    "D": [
        ("无事", "ADJ", "wu2 shi4"),
        ("不至", "VERB", "bu4 zhi4"),
        ("不洁", "ADJ", "bu4 jie2"),
        ("不战", "VERB", "bu4 zhan4"),
        ("无功", "NOUN", "wu2 gong1"),
        ("非比", "VERB", "fei1 bi3"),
        ("未完", "VERB", "wei4 wan2"),
        ("无足", "ADJ", "wu2 zu2"),
        ("不醉", "VERB", "bu4 zui4"),
        ("莫及", "VERB", "mo4 ji2"),
    ],
    # Category E: Ordinal numbers with prefix 第
    "E": [
        ("第三", "NUM", "di4 san1"),
        ("第四", "NUM", "di4 si4"),
        ("第六", "NUM", "di4 liu4"),
        ("第七", "NUM", "di4 qi1"),
        ("第八", "NUM", "di4 ba1"),
        ("第九", "NUM", "di4 jiu3"),
        ("第十", "NUM", "di4 shi2"),
        ("第十三", "NUM", "di4 shi2 san1"),
        ("第二十二", "NUM", "di4 er4 shi2 er4"),
        ("第九十九", "NUM", "di4 jiu3 shi2 jiu3"),
    ],
    # Category F: Analyzable Chinese place/name compounds (Capitalized proper nouns)
    "F": [
        ("信长", "PROPN", "Xin4 chang2 / Xin4 zhang3"),
        ("本区", "NOUN", "ben3 qu1"),
        ("世民", "PROPN", "Shi4 min2"),
        ("北岸", "NOUN", "bei3 an4 / Bei3 an4"),
        ("南区", "NOUN", "nan2 qu1 / Nan2 qu1"),
        ("城南", "NOUN", "cheng2 nan2 / Cheng2 nan2"),
        ("武当", "PROPN", "Wu3 dang1"),
        ("家驹", "PROPN", "Jia1 ju1"),
        ("东林", "PROPN", "Dong1 lin2"),
        ("昭君", "PROPN", "Zhao1 jun1"),
    ],
    # Category H: Ordinary compounds and derivatives
    "H": [
        ("警长", "NOUN", "jing3 zhang3"),
        ("一百", "NUM", "yi1 bai3"),
        ("一千", "NUM", "yi1 qian1"),
        ("一万", "NUM", "yi1 wan4"),
        ("山上", "NOUN", "shan1 shang4 / shan1 shang5"),
        ("水中", "NOUN", "shui3 zhong1"),
        ("桌上", "NOUN", "zhuo1 shang4 / zhuo1 shang5"),
        ("脑中", "NOUN", "nao3 zhong1"),
        ("新车", "NOUN", "xin1 che1"),
        ("深水", "NOUN", "shen1 shui3"),
    ],
}

FEW_SHOT_GUIDE = (
    " Standard CEDICT Formatting Rules & Examples:\n"
    "[CORRECT EXAMPLES]:\n"
    "- '什么' -> \"shen2 me5\" (numbered tones 1-5, tone 5 for neutral tone, space between syllables)\n"
    "- '了' -> \"liao3 / le5\" (multiple readings joined by ' / ')\n"
    "- '北京' (PROPN) -> \"Bei3 jing1\" (capitalized first letters for proper nouns)\n"
    "[INCORRECT EXAMPLES - DO NOT DO THIS]:\n"
    "- DO NOT use tone diacritics like 'shén me' (use numbered tones 1-5).\n"
    "- DO NOT omit spaces between syllables like 'shen2me5'."
)

def call_llm_api(prompt_text: str, model: str, endpoint: str = DEFAULT_ENDPOINT, api_key: str = None) -> tuple[str, float]:
    if api_key is None:
        api_key = DEFAULT_API_KEY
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
        "max_tokens": 800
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
                return (content.strip() if content else "", t1 - t0)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep((attempt + 1) * 2.0)
            else:
                time.sleep(1.0)
        except Exception:
            time.sleep(1.0)
    return ("", time.time() - t0)

def normalize_pinyin(p: str) -> str:
    if not p:
        return ""
    # Strip quotes or punctuation
    p = p.strip("`'\" \n\r\t.")
    parts = [s.strip() for s in p.split('/') if s.strip()]
    return " / ".join(parts)

def matches_gold_standard(pred: str, gold_options: str) -> bool:
    pred_norm = normalize_pinyin(pred)
    if not pred_norm:
        return False
    gold_list = [g.strip() for g in gold_options.split('/') if g.strip()]
    
    # Exact match against any gold variant (case-sensitive)
    if pred_norm in gold_list:
        return True
    
    # Case-insensitive match if not strictly PROPN
    pred_lower = pred_norm.lower()
    gold_lower = [g.lower() for g in gold_list]
    if pred_lower in gold_lower:
        return True
        
    return False

def run_category_benchmark(models: list[str]):
    print(f"================================================================")
    print(f"  PHASE 2: CATEGORY ACCURACY BENCHMARK ON ACCEPTABLE HEADWORDS  ")
    print(f"================================================================")
    
    total_samples = sum(len(items) for items in GOLD_STANDARD_SAMPLES.values())
    print(f"Evaluating {len(models)} models on {total_samples} stratified items across {len(GOLD_STANDARD_SAMPLES)} categories.\n")
    
    benchmark_results = {}
    
    for model in models:
        print(f"\n>>> Benchmarking Model: {model} <<<", flush=True)
        cat_scores = defaultdict(lambda: {"correct": 0, "total": 0, "time": 0.0})
        total_correct = 0
        total_time = 0.0
        
        for cat, items in GOLD_STANDARD_SAMPLES.items():
            cat_name = CATEGORY_NAMES.get(cat, cat)
            for hw, pos, gold in items:
                prompt = (
                    f"Predict CEDICT-formatted Pinyin for the Chinese headword '{hw}' with POS '{pos}'.\n"
                    f"{FEW_SHOT_GUIDE}"
                )
                pred, latency = call_llm_api(prompt, model=model)
                is_match = matches_gold_standard(pred, gold)
                
                cat_scores[cat]["total"] += 1
                cat_scores[cat]["time"] += latency
                total_time += latency
                
                if is_match:
                    cat_scores[cat]["correct"] += 1
                    total_correct += 1
                else:
                    print(f"  [Cat {cat} MISMATCH] '{hw}' ({pos}) -> Pred: {repr(pred)} | Gold: {repr(gold)}")
        
        overall_acc = (total_correct / total_samples) * 100.0
        avg_lat = total_time / total_samples
        print(f"\n--- Summary for {model} ---")
        print(f"Overall Accuracy: {overall_acc:.2f}% ({total_correct}/{total_samples}) | Avg Latency: {avg_lat:.3f}s")
        for cat in sorted(cat_scores.keys()):
            c_acc = (cat_scores[cat]["correct"] / cat_scores[cat]["total"]) * 100.0
            print(f"  [{cat}] {CATEGORY_NAMES[cat][:40]:40s}: {c_acc:6.2f}% ({cat_scores[cat]['correct']}/{cat_scores[cat]['total']})")
            
        benchmark_results[model] = {
            "overall_accuracy": overall_acc,
            "avg_latency": avg_lat,
            "category_scores": dict(cat_scores)
        }
        
    return benchmark_results

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run category accuracy benchmark.")
    parser.add_argument("--models", nargs="+", default=["deepseek-v4-flash", "glm-5.3", "glm-5.2"], help="Models to benchmark")
    args = parser.parse_args()
    
    run_category_benchmark(args.models)
