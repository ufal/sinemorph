#!/usr/bin/env python3
"""
Evaluate LLM vs. Statistical Tests (Frequency, PMI, Cosine Sim) on a 100-Word Gold Sample
========================================================================================

Runs an end-to-end benchmark on 100 gold-annotated 3-character compounds:
  1. Test 1: Substring Frequency (Freq(AB) vs. Freq(BC))
  2. Test 2: Pointwise Mutual Information (PMI / NPMI)
  3. Test 3: BERT Cosine Similarity (cos(AB, ABC) vs. cos(BC, ABC))
  4. Test 4: LLM Zero-Shot Prediction (GLM-5.3 via e-infra API)
  5. Combined Models:
     - Statistical Ensemble (Freq + PMI)
     - Tri-Model Ensemble (Freq + PMI + Cosine)
     - All Models Combined (Freq + PMI + Cosine + LLM)

Usage:
  python scripts/test_llm_disambiguation.py [--sample-size 100] [--model glm-5.3]
"""

import os
import sys
import csv
import json
import math
import time
import random
import argparse
import urllib.request
from collections import defaultdict, Counter
from typing import Dict, List, Tuple, Any

import numpy as np

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
except ImportError:
    t2s = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)

DEFAULT_VIKI_PATH = os.path.join(
    REPO_ROOT, "data", "raw", "error_morph_removal",
    "Tříznaková slova a existence jejich podřetězců jako samostatných slov - new ann. for B..csv"
)
DEFAULT_SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
DEFAULT_DERIVATIONS_PATH = os.path.join(REPO_ROOT, "neo4j", "output", "word_base_derivations.tsv")
DEFAULT_OUTPUT_TSV = os.path.join(REPO_ROOT, "data", "morphemes", "output", "llm_disambiguation_sample100.tsv")
CACHE_FILE = os.path.join(REPO_ROOT, "data", "morphemes", "output", "llm_cache_disambiguation.json")

# Load environment variable
ENV_PATH = os.path.join(REPO_ROOT, ".env")
if os.path.exists(ENV_PATH):
    with open(ENV_PATH, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip().startswith('E_INFRA_API_TOKEN='):
                os.environ['E_INFRA_API_TOKEN'] = line.strip().split('=', 1)[1].strip()

DEFAULT_ENDPOINT = "https://llm.ai.e-infra.cz/v1/chat/completions"
DEFAULT_MODEL = "glm-5.3"


# -----------------------------------------------------------------------------
# 1. Data Loading & Sampling
# -----------------------------------------------------------------------------

def load_lexicon_and_counts(sinemorph_path: str):
    """Loads Sinemorph word frequencies and computes character unigrams/bigrams."""
    print(f"Loading Sinemorph lexicon from {sinemorph_path}...")
    word_freq = defaultdict(float)
    char_unigrams = defaultdict(float)
    char_bigrams = defaultdict(float)

    with open(sinemorph_path, 'r', encoding='utf-8') as f:
        for r in csv.DictReader(f, delimiter='\t'):
            hw = r['headword'].strip()
            hw_s = t2s.convert(hw) if t2s else hw
            try:
                fval = float(r.get('freq_ppm', 0.0))
            except ValueError:
                fval = 0.0
            word_freq[hw] = max(word_freq[hw], fval)
            word_freq[hw_s] = max(word_freq[hw_s], fval)
            for c in hw_s:
                char_unigrams[c] += fval
            for i in range(len(hw_s) - 1):
                bg = hw_s[i:i+2]
                char_bigrams[bg] += fval

    total_u = max(sum(char_unigrams.values()), 1.0)
    total_b = max(sum(char_bigrams.values()), 1.0)
    print(f"Loaded {len(word_freq):,} lexical entries.")
    return word_freq, char_unigrams, char_bigrams, total_u, total_b


def load_gold_sample(viki_path: str, derivations_path: str, sample_size: int = 100, seed: int = 42) -> List[Dict[str, Any]]:
    """
    Loads verified gold standard items from Viki's annotations (from the 2,598 benchmark set)
    and draws a stratified random sample of size `sample_size`.
    """
    print(f"Loading verified gold standard dataset from {viki_path}...")
    our_derivations = {}
    if os.path.exists(derivations_path):
        with open(derivations_path, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                hw = r['compound_headword']
                our_derivations[hw] = r
                if t2s:
                    our_derivations[t2s.convert(hw)] = r

    gold_items = []
    with open(viki_path, 'r', encoding='utf-8') as f:
        for row in csv.reader(f):
            if len(row) < 13:
                continue
            w_trad = row[0].strip()
            if len(w_trad) != 3:
                continue
            struct = row[12].strip().replace('[', '').replace(']', '').replace('(', '').replace(')', '').replace('/', '').lower()
            if struct not in ('ab+c', 'a+bc'):
                continue
            gold_branch = 'left' if struct == 'ab+c' else 'right'
            w_simp = t2s.convert(w_trad) if t2s else w_trad

            pred = our_derivations.get(w_trad) or our_derivations.get(w_simp)
            if pred:
                gold_items.append({
                    'word_trad': w_trad,
                    'word_simp': w_simp,
                    'gold_branch': gold_branch,
                    'char_a': w_simp[0],
                    'char_b': w_simp[1],
                    'char_c': w_simp[2],
                    'ab_simp': w_simp[:2],
                    'bc_simp': w_simp[1:],
                    'viki_type': row[6].strip() if len(row) > 6 else '',
                    'rule_reason': pred.get('rule_reason', '')
                })

    print(f"Total available Gold Standard items: {len(gold_items):,} (Left: {sum(1 for x in gold_items if x['gold_branch']=='left')}, Right: {sum(1 for x in gold_items if x['gold_branch']=='right')})")

    # Stratified sampling to ensure both left and right branching are well represented
    left_items = [x for x in gold_items if x['gold_branch'] == 'left']
    right_items = [x for x in gold_items if x['gold_branch'] == 'right']

    rng = random.Random(seed)
    rng.shuffle(left_items)
    rng.shuffle(right_items)

    # 50 left, 50 right for a balanced, challenging evaluation
    n_right = min(sample_size // 2, len(right_items))
    n_left = sample_size - n_right

    sample = left_items[:n_left] + right_items[:n_right]
    rng.shuffle(sample)

    print(f"Sampled {len(sample)} items for evaluation (Left: {sum(1 for x in sample if x['gold_branch']=='left')}, Right: {sum(1 for x in sample if x['gold_branch']=='right')})")
    return sample


# -----------------------------------------------------------------------------
# 2. Test Implementations
# -----------------------------------------------------------------------------

def evaluate_test1_frequency(items: List[Dict[str, Any]], word_freq: Dict[str, float]) -> List[Dict[str, Any]]:
    """Test 1: Substring Frequency Comparison."""
    results = []
    for it in items:
        f_ab = word_freq.get(it['ab_simp'], 0.0)
        f_bc = word_freq.get(it['bc_simp'], 0.0)
        pred = 'left' if f_ab > f_bc else ('right' if f_bc > f_ab else 'tie')
        margin = math.log10((f_ab + 1e-2) / (f_bc + 1e-2))
        results.append({'pred': pred, 'f_ab': f_ab, 'f_bc': f_bc, 'margin': margin})
    return results


def evaluate_test2_pmi(items: List[Dict[str, Any]], char_u, char_b, total_u, total_b) -> List[Dict[str, Any]]:
    """Test 2: Pointwise Mutual Information & NPMI."""
    results = []
    for it in items:
        a, b, c = it['char_a'], it['char_b'], it['char_c']
        ab, bc = it['ab_simp'], it['bc_simp']

        c_a = max(char_u.get(a, 0.0), 1e-5)
        c_b = max(char_u.get(b, 0.0), 1e-5)
        c_c = max(char_u.get(c, 0.0), 1e-5)
        c_ab = max(char_b.get(ab, 0.0), 1e-6)
        c_bc = max(char_b.get(bc, 0.0), 1e-6)

        p_a = c_a / total_u
        p_b = c_b / total_u
        p_c = c_c / total_u
        p_ab = c_ab / total_b
        p_bc = c_bc / total_b

        pmi_ab = math.log2(p_ab / (p_a * p_b))
        pmi_bc = math.log2(p_bc / (p_b * p_c))

        denom_ab = -math.log2(p_ab) if p_ab > 0 else 1.0
        denom_bc = -math.log2(p_bc) if p_bc > 0 else 1.0
        npmi_ab = pmi_ab / denom_ab
        npmi_bc = pmi_bc / denom_bc

        pred = 'left' if npmi_ab > npmi_bc else ('right' if npmi_bc > npmi_ab else 'tie')
        margin = npmi_ab - npmi_bc
        results.append({'pred': pred, 'pmi_ab': pmi_ab, 'pmi_bc': pmi_bc, 'npmi_ab': npmi_ab, 'npmi_bc': npmi_bc, 'margin': margin})
    return results


def evaluate_test3_cosine(items: List[Dict[str, Any]], model_name="bert-base-chinese") -> List[Dict[str, Any]]:
    """Test 3: BERT Cosine Similarity with Full Word."""
    print("Computing BERT embeddings for Test 3...")
    import torch
    from transformers import BertTokenizer, BertModel

    device = "cpu"
    tok = BertTokenizer.from_pretrained(model_name)
    mod = BertModel.from_pretrained(model_name).to(device)
    mod.eval()

    texts = set()
    for it in items:
        texts.add(it['word_simp'])
        texts.add(it['ab_simp'])
        texts.add(it['bc_simp'])
    unique_texts = sorted(list(texts))

    embeddings = {}
    batch_size = 128
    for i in range(0, len(unique_texts), batch_size):
        batch = unique_texts[i:i + batch_size]
        inputs = tok(batch, padding=True, truncation=True, return_tensors='pt')
        with torch.no_grad():
            out = mod(**inputs)
        mask = inputs['attention_mask']
        for j, t in enumerate(batch):
            seq_len = mask[j].sum().item()
            if seq_len > 2:
                emb = out.last_hidden_state[j, 1:seq_len-1].mean(dim=0).numpy()
            else:
                emb = out.last_hidden_state[j, 0].numpy()
            embeddings[t] = emb

    def cos_sim(v1, v2):
        dot = np.dot(v1, v2)
        norm = np.linalg.norm(v1) * np.linalg.norm(v2)
        return float(dot / norm) if norm > 0 else 0.0

    results = []
    for it in items:
        v_w = embeddings[it['word_simp']]
        v_ab = embeddings[it['ab_simp']]
        v_bc = embeddings[it['bc_simp']]
        s_ab = cos_sim(v_ab, v_w)
        s_bc = cos_sim(v_bc, v_w)
        pred = 'left' if s_ab > s_bc else ('right' if s_bc > s_ab else 'tie')
        results.append({'pred': pred, 'cos_ab': s_ab, 'cos_bc': s_bc, 'margin': s_ab - s_bc})
    return results


# -----------------------------------------------------------------------------
# 3. Test 4: LLM API Integration
# -----------------------------------------------------------------------------

def load_llm_cache() -> Dict[str, str]:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_llm_cache(cache: Dict[str, str]):
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def call_llm_batch(words_batch: List[Dict[str, Any]], endpoint: str, model: str, api_key: str) -> Dict[str, str]:
    """Sends a batch of 3-character words to the LLM for constituent bracketing."""
    prompt_words = [f"{w['word_simp']} ({w['word_trad']}): [[{w['ab_simp']}]+{w['char_c']}] vs [{w['char_a']}+[{w['bc_simp']}]]" for w in words_batch]
    
    prompt = (
        "You are an expert Chinese computational linguist specializing in word formation structure (构词法).\n"
        "For each 3-character Chinese compound word ABC, determine its immediate constituent bracketing:\n"
        "- \"LEFT\": [[AB] + C] (AB is the base constituent/root/compound, C is attached suffix/root)\n"
        "- \"RIGHT\": [A + [BC]] (BC is the base constituent/root/compound, A is attached prefix/root)\n\n"
        "Guidelines:\n"
        "1. Identify the primary syntactic/semantic base. E.g., 公约数 = [公 + [约数]] (RIGHT, 'common' + 'divisor'); 淋巴结 = [[淋巴] + 结] (LEFT, 'lymph' + 'node').\n"
        "2. If AB is an affix-attached root (like 自动+化), it is LEFT. If A is an affix (like 超+声波), it is RIGHT.\n\n"
        "Respond ONLY with a valid JSON array of objects with keys \"word\" (the simplified word) and \"branch\" (\"LEFT\" or \"RIGHT\").\n"
        "Words to annotate:\n" + "\n".join(prompt_words)
    )

    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 1000
    }

    req = urllib.request.Request(endpoint, data=json.dumps(payload).encode('utf-8'), headers=headers)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                raw_content = data['choices'][0]['message']['content'].strip()

                # Extract JSON array
                start_idx = raw_content.find('[')
                end_idx = raw_content.rfind(']')
                if start_idx != -1 and end_idx != -1:
                    json_str = raw_content[start_idx:end_idx+1]
                    parsed = json.loads(json_str)
                    res_map = {}
                    for item in parsed:
                        w = item.get('word', '').strip()
                        b = item.get('branch', '').strip().lower()
                        if 'left' in b: res_map[w] = 'left'
                        elif 'right' in b: res_map[w] = 'right'
                    return res_map
        except Exception as e:
            print(f"  Attempt {attempt+1} failed: {e}. Retrying in 2s...")
            time.sleep(2.0)

    return {}


def evaluate_test4_llm(
    items: List[Dict[str, Any]],
    endpoint: str = DEFAULT_ENDPOINT,
    model: str = DEFAULT_MODEL,
    batch_size: int = 20
) -> List[Dict[str, Any]]:
    """Runs LLM zero-shot prediction on all items with batching and caching."""
    api_key = os.environ.get("E_INFRA_API_TOKEN", "")
    if not api_key:
        print("Warning: E_INFRA_API_TOKEN not found. Skipping LLM API.")
        return [{'pred': 'tie', 'model': model} for _ in items]

    cache = load_llm_cache()
    missing_items = [it for it in items if it['word_simp'] not in cache]

    if missing_items:
        print(f"Calling {model} via e-infra API for {len(missing_items)} words in batches of {batch_size}...")
        for i in range(0, len(missing_items), batch_size):
            batch = missing_items[i:i + batch_size]
            print(f"  Sending batch {i//batch_size + 1}/{(len(missing_items)+batch_size-1)//batch_size} ({len(batch)} words)...")
            batch_results = call_llm_batch(batch, endpoint, model, api_key)
            for it in batch:
                w = it['word_simp']
                if w in batch_results:
                    cache[w] = batch_results[w]
                elif it['word_trad'] in batch_results:
                    cache[w] = batch_results[it['word_trad']]
            save_llm_cache(cache)
            time.sleep(0.5)

    results = []
    for it in items:
        pred = cache.get(it['word_simp'], 'tie')
        results.append({'pred': pred, 'model': model})
    return results


# -----------------------------------------------------------------------------
# 4. Ensembles & Combinations
# -----------------------------------------------------------------------------

def evaluate_ensembles(
    res_f: List[Dict[str, Any]],
    res_p: List[Dict[str, Any]],
    res_c: List[Dict[str, Any]],
    res_llm: List[Dict[str, Any]],
    items: List[Dict[str, Any]]
) -> Dict[str, List[str]]:
    """
    Evaluates:
      1. Statistical Ensemble (Freq + PMI)
      2. Tri-Model Ensemble (Freq + PMI + Cosine)
      3. All Models Combined (Freq + PMI + Cosine + LLM)
      4. Hybrid Cascade (LLM when uncertain / tie-breaker)
    """
    ens_stat = []
    ens_tri = []
    ens_all = []
    ens_hybrid = []

    for f, p, c, l, it in zip(res_f, res_p, res_c, res_llm, items):
        # 1. Statistical (Freq + PMI)
        if f['pred'] == p['pred'] and f['pred'] in ('left', 'right'):
            stat_pred = f['pred']
        else:
            stat_pred = p['pred'] if abs(p['margin']) > 0.05 else f['pred']
        ens_stat.append(stat_pred)

        # 2. Tri-Model (Freq + PMI + Cosine Majority)
        votes_3 = [f['pred'], p['pred'], c['pred']]
        cnt_3 = Counter(v for v in votes_3 if v in ('left', 'right'))
        if cnt_3['left'] > cnt_3['right']:
            tri_pred = 'left'
        elif cnt_3['right'] > cnt_3['left']:
            tri_pred = 'right'
        else:
            tri_pred = stat_pred
        ens_tri.append(tri_pred)

        # 3. All Models Combined (Freq + PMI + Cosine + LLM)
        # Weighting: LLM gets weight 2, others weight 1
        weights = defaultdict(float)
        if f['pred'] in ('left', 'right'): weights[f['pred']] += 1.0
        if p['pred'] in ('left', 'right'): weights[p['pred']] += 1.0
        if c['pred'] in ('left', 'right'): weights[c['pred']] += 0.5
        if l['pred'] in ('left', 'right'): weights[l['pred']] += 2.0

        all_pred = max(weights.keys(), key=lambda k: weights[k]) if weights else 'tie'
        ens_all.append(all_pred)

        # 4. Hybrid Cascade: Trust Freq/PMI if strong margin; otherwise rely on LLM
        if abs(f['margin']) >= 1.0 and f['pred'] == p['pred']:
            hybrid_pred = f['pred']
        elif l['pred'] in ('left', 'right'):
            hybrid_pred = l['pred']
        else:
            hybrid_pred = stat_pred
        ens_hybrid.append(hybrid_pred)

    return {
        'Statistical (Freq + PMI)': ens_stat,
        'Tri-Model (Freq + PMI + Cosine)': ens_tri,
        'All Combined (Freq + PMI + Cos + LLM)': ens_all,
        'Hybrid Cascade (LLM Arbitrated)': ens_hybrid
    }


# -----------------------------------------------------------------------------
# 5. Reporting & Results Export
# -----------------------------------------------------------------------------

def print_results_table(items: List[Dict[str, Any]], all_predictions: Dict[str, List[str]]):
    """Prints a comparative benchmark summary table."""
    gold = [x['gold_branch'] for x in items]
    N = len(gold)
    left_n = sum(1 for g in gold if g == 'left')
    right_n = sum(1 for g in gold if g == 'right')

    print("\n" + "=" * 94)
    print(f"BENCHMARK RESULTS ON {N} GOLD STANDARD WORDS (Left: {left_n} [{left_n/N*100:.1f}%], Right: {right_n} [{right_n/N*100:.1f}%])")
    print("=" * 94)
    header = f"{'Method':<36} | {'Accuracy':<10} | {'Correct/Total':<14} | {'F1 (Right)':<11} | {'F1 (Left)':<11} | {'Ties':<5}"
    print(header)
    print("-" * 94)

    for name, preds in all_predictions.items():
        correct = sum(1 for p, g in zip(preds, gold) if p == g)
        ties = sum(1 for p in preds if p == 'tie')
        acc = correct / N

        tp_r = sum(1 for p, g in zip(preds, gold) if p == 'right' and g == 'right')
        fp_r = sum(1 for p, g in zip(preds, gold) if p == 'right' and g == 'left')
        fn_r = sum(1 for p, g in zip(preds, gold) if p != 'right' and g == 'right')
        f1_r = 2 * tp_r / (2 * tp_r + fp_r + fn_r) if (2 * tp_r + fp_r + fn_r) > 0 else 0.0

        tp_l = sum(1 for p, g in zip(preds, gold) if p == 'left' and g == 'left')
        fp_l = sum(1 for p, g in zip(preds, gold) if p == 'left' and g == 'right')
        fn_l = sum(1 for p, g in zip(preds, gold) if p != 'left' and g == 'left')
        f1_l = 2 * tp_l / (2 * tp_l + fp_l + fn_l) if (2 * tp_l + fp_l + fn_l) > 0 else 0.0

        acc_str = f"{acc*100:.2f}%"
        cnt_str = f"{correct}/{N}"
        f1_r_str = f"{f1_r*100:.2f}%"
        f1_l_str = f"{f1_l*100:.2f}%"
        print(f"{name:<36} | {acc_str:<10} | {cnt_str:<14} | {f1_r_str:<11} | {f1_l_str:<11} | {str(ties):<5}")
    print("=" * 94)


def save_benchmark_tsv(output_path: str, items: List[Dict[str, Any]], res_f, res_p, res_c, res_l, ensembles):
    """Exports full predictions and features to TSV."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f, delimiter='\t')
        writer.writerow([
            'word_trad', 'word_simp', 'ab', 'bc', 'gold_branch',
            'pred_freq', 'f_ab', 'f_bc',
            'pred_pmi', 'npmi_ab', 'npmi_bc',
            'pred_cosine', 'cos_ab', 'cos_bc',
            'pred_llm',
            'pred_stat_ensemble', 'pred_all_combined',
            'llm_correct', 'all_combined_correct'
        ])
        for i, it in enumerate(items):
            g = it['gold_branch']
            writer.writerow([
                it['word_trad'], it['word_simp'], it['ab_simp'], it['bc_simp'], g,
                res_f[i]['pred'], f"{res_f[i]['f_ab']:.1f}", f"{res_f[i]['f_bc']:.1f}",
                res_p[i]['pred'], f"{res_p[i]['npmi_ab']:.3f}", f"{res_p[i]['npmi_bc']:.3f}",
                res_c[i]['pred'], f"{res_c[i]['cos_ab']:.3f}", f"{res_c[i]['cos_bc']:.3f}",
                res_l[i]['pred'],
                ensembles['Statistical (Freq + PMI)'][i],
                ensembles['All Combined (Freq + PMI + Cos + LLM)'][i],
                res_l[i]['pred'] == g,
                ensembles['All Combined (Freq + PMI + Cos + LLM)'][i] == g
            ])
    print(f"\nDetailed sample predictions saved to: {output_path}")


# -----------------------------------------------------------------------------
# 6. Main Flow
# -----------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Evaluate LLM vs. Statistical Tests on a 100-Word Gold Sample.")
    parser.add_argument("--viki-path", default=DEFAULT_VIKI_PATH, help="Path to Viki's annotations CSV")
    parser.add_argument("--sinemorph-path", default=DEFAULT_SINEMORPH_PATH, help="Path to sinemorph-0.6.tsv")
    parser.add_argument("--sample-size", type=int, default=100, help="Sample size from gold data (default: 100)")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="LLM model (default: glm-5.3)")
    parser.add_argument("--output", default=DEFAULT_OUTPUT_TSV, help="Output TSV path")
    args = parser.parse_args()

    # 1. Load Lexicon & Frequency Statistics
    word_freq, char_u, char_b, total_u, total_b = load_lexicon_and_counts(args.sinemorph_path)

    # 2. Draw 100-Word Stratified Gold Sample
    gold_sample = load_gold_sample(args.viki_path, DEFAULT_DERIVATIONS_PATH, sample_size=args.sample_size)

    # 3. Evaluate Test 1: Substring Frequency
    print("\nRunning Test 1: Substring Frequency...")
    res_f = evaluate_test1_frequency(gold_sample, word_freq)

    # 4. Evaluate Test 2: Pointwise Mutual Information
    print("Running Test 2: Pointwise Mutual Information (NPMI)...")
    res_p = evaluate_test2_pmi(gold_sample, char_u, char_b, total_u, total_b)

    # 5. Evaluate Test 3: BERT Cosine Similarity
    print("Running Test 3: BERT Cosine Similarity...")
    res_c = evaluate_test3_cosine(gold_sample)

    # 6. Evaluate Test 4: LLM Zero-Shot Prediction (GLM-5.3)
    print("Running Test 4: LLM Prediction (GLM-5.3)...")
    res_l = evaluate_test4_llm(gold_sample, model=args.model)

    # 7. Evaluate Ensembles
    print("Evaluating Combined Ensembles...")
    ensembles = evaluate_ensembles(res_f, res_p, res_c, res_l, gold_sample)

    # 8. Report Results
    all_predictions = {
        "Test 1: Substring Frequency": [x['pred'] for x in res_f],
        "Test 2: Pointwise Mutual Inf (NPMI)": [x['pred'] for x in res_p],
        "Test 3: BERT Cosine Similarity": [x['pred'] for x in res_c],
        f"Test 4: LLM ({args.model})": [x['pred'] for x in res_l],
        **ensembles
    }

    print_results_table(gold_sample, all_predictions)
    save_benchmark_tsv(args.output, gold_sample, res_f, res_p, res_c, res_l, ensembles)


if __name__ == "__main__":
    main()
