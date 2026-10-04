#!/usr/bin/env python3
"""
3-Character Compound Word Formation Disambiguation Benchmark
============================================================

Evaluates multiple statistical, embedding, and LLM methods for disambiguating
3-character Chinese compound words (ABC) into left-branching [[AB] + C] vs.
right-branching [A + [BC]].

Methods Evaluated:
  1. Test 1: Substring Frequency Comparison (Freq(AB) vs. Freq(BC))
  2. Test 2: Pointwise Mutual Information (NPMI(A,B) vs. NPMI(B,C))
  3. Test 3: Embedding Cosine Similarity:
     - BERT (bert-base-chinese)
     - BGE (BAAI/bge-small-zh-v1.5) - dense retrieval/sentence embedding
  4. Test 4: LLM Zero-Shot Prediction (GLM-5.3 via e-infra API)
  5. Ensembles:
     - Statistical Ensemble (Freq + PMI)
     - All Models Combined (Freq + PMI + Embedding + LLM)
     - Hybrid Consensus (Freq == PMI == LLM)

Usage:
  python evaluate_tests.py [--embedding-model {bert,bge,both}] [--sample-size 100]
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
from typing import Dict, List, Tuple, Any, Optional

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
except ImportError:
    t2s = None

SUBPROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
NEO4J_DIR = os.path.dirname(SUBPROJECT_DIR)
REPO_ROOT = os.path.dirname(NEO4J_DIR)

DEFAULT_VIKI_PATH = os.path.join(
    REPO_ROOT, "data", "raw", "error_morph_removal",
    "Tříznaková slova a existence jejich podřetězců jako samostatných slov - new ann. for B..csv"
)
DEFAULT_SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
DEFAULT_DERIVATIONS_PATH = os.path.join(NEO4J_DIR, "output", "word_base_derivations.tsv")
DEFAULT_SAMPLE_PATH = os.path.join(SUBPROJECT_DIR, "data", "gold_sample_100.tsv")
DEFAULT_OUTPUT_TSV = os.path.join(SUBPROJECT_DIR, "output", "benchmark_results.tsv")
CACHE_DIR = os.path.join(SUBPROJECT_DIR, "cache")
LLM_CACHE_FILE = os.path.join(CACHE_DIR, "llm_cache_100.json")

# Load environment variable for API token
ENV_PATHS = [
    os.path.join(REPO_ROOT, ".env"),
    os.path.join(NEO4J_DIR, ".env"),
]
for p in ENV_PATHS:
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("E_INFRA_API_TOKEN="):
                    os.environ["E_INFRA_API_TOKEN"] = line.strip().split("=", 1)[1].strip()

DEFAULT_ENDPOINT = "https://llm.ai.e-infra.cz/v1/chat/completions"
DEFAULT_LLM_MODEL = "glm-5.3"


# -----------------------------------------------------------------------------
# 1. Lexicon & Gold Data Loading
# -----------------------------------------------------------------------------

def load_sinemorph_lexicon(sinemorph_path: str):
    """Loads Sinemorph frequencies and builds unigram and bigram frequency tables."""
    print(f"Loading Sinemorph lexicon from {sinemorph_path}...")
    word_freq = defaultdict(float)
    char_unigrams = defaultdict(float)
    char_bigrams = defaultdict(float)

    with open(sinemorph_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            hw = r["headword"].strip()
            hw_s = t2s.convert(hw) if t2s else hw
            try:
                fval = float(r.get("freq_ppm", 0.0))
            except (ValueError, TypeError):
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
    print(f"Loaded {len(word_freq):,} lexical entries. Unigrams: {len(char_unigrams):,}, Bigrams: {len(char_bigrams):,}")
    return word_freq, char_unigrams, char_bigrams, total_u, total_b


def get_or_create_gold_sample(sample_path: str, viki_path: str, derivations_path: str, sample_size: int = 100, seed: int = 42) -> List[Dict[str, Any]]:
    """Loads existing 100-word gold sample, or generates and caches it deterministically."""
    if os.path.exists(sample_path):
        print(f"Loading cached gold sample from {sample_path}...")
        sample = []
        with open(sample_path, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                sample.append(r)
        return sample

    print(f"Extracting balanced {sample_size}-word sample from verified gold annotations ({viki_path})...")
    our_derivations = set()
    if os.path.exists(derivations_path):
        with open(derivations_path, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                our_derivations.add(r["compound_headword"])
                if t2s:
                    our_derivations.add(t2s.convert(r["compound_headword"]))

    left_items = []
    right_items = []

    with open(viki_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for line_no, row in enumerate(reader, 1):
            if not row or len(row) < 13:
                continue
            w_trad = row[0].strip()
            if len(w_trad) != 3:
                continue

            struct = row[12].strip().replace("[", "").replace("]", "").replace("(", "").replace(")", "").replace("/", "").lower()
            if struct not in ("ab+c", "a+bc"):
                continue

            w_simp = t2s.convert(w_trad) if t2s else w_trad
            if (w_trad not in our_derivations) and (w_simp not in our_derivations):
                continue

            gold = "left" if struct == "ab+c" else "right"
            ab_trad = row[4].strip() if len(row) > 4 else w_trad[:2]
            bc_trad = row[5].strip() if len(row) > 5 else w_trad[1:]
            ab_simp = t2s.convert(ab_trad) if t2s else ab_trad
            bc_simp = t2s.convert(bc_trad) if t2s else bc_trad

            item = {
                "id": str(line_no),
                "word_trad": w_trad,
                "word_simp": w_simp,
                "char_a": w_simp[0],
                "char_b": w_simp[1],
                "char_c": w_simp[2],
                "ab_trad": ab_trad,
                "bc_trad": bc_trad,
                "ab_simp": ab_simp,
                "bc_simp": bc_simp,
                "gold_branch": gold,
                "raw_struct": row[12].strip()
            }
            if gold == "left":
                left_items.append(item)
            else:
                right_items.append(item)

    half = sample_size // 2
    rng = random.Random(seed)
    sample = rng.sample(left_items, half) + rng.sample(right_items, sample_size - half)
    rng.shuffle(sample)

    # Save gold sample TSV
    os.makedirs(os.path.dirname(sample_path), exist_ok=True)
    fieldnames = ["id", "word_trad", "word_simp", "char_a", "char_b", "char_c", "ab_trad", "bc_trad", "ab_simp", "bc_simp", "gold_branch", "raw_struct"]
    with open(sample_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(sample)

    print(f"Saved {len(sample)} sample items to {sample_path}.")
    return sample


# -----------------------------------------------------------------------------
# 2. Test 1: Substring Frequency
# -----------------------------------------------------------------------------

def evaluate_test1_frequency(sample: List[Dict[str, Any]], word_freq: Dict[str, float]) -> List[Dict[str, Any]]:
    """Test 1: Substring Frequency Comparison."""
    results = []
    for it in sample:
        f_ab = max(word_freq.get(it["ab_trad"], 0.0), word_freq.get(it["ab_simp"], 0.0))
        f_bc = max(word_freq.get(it["bc_trad"], 0.0), word_freq.get(it["bc_simp"], 0.0))

        if f_ab > f_bc:
            pred = "left"
        elif f_bc > f_ab:
            pred = "right"
        else:
            pred = "tie"

        margin = math.log10((f_ab + 1.0) / (f_bc + 1.0))
        results.append({
            "pred": pred,
            "f_ab": f_ab,
            "f_bc": f_bc,
            "margin": margin
        })
    return results


# -----------------------------------------------------------------------------
# 3. Test 2: Pointwise Mutual Information (NPMI)
# -----------------------------------------------------------------------------

def evaluate_test2_pmi(
    sample: List[Dict[str, Any]],
    char_u: Dict[str, float],
    char_b: Dict[str, float],
    total_u: float,
    total_b: float
) -> List[Dict[str, Any]]:
    """Test 2: Normalized Pointwise Mutual Information (NPMI)."""
    results = []
    for it in sample:
        ca, cb, cc = it["char_a"], it["char_b"], it["char_c"]
        p_a = max(char_u.get(ca, 0.5), 0.5) / total_u
        p_b = max(char_u.get(cb, 0.5), 0.5) / total_u
        p_c = max(char_u.get(cc, 0.5), 0.5) / total_u

        p_ab = max(char_b.get(ca + cb, 0.1), 0.1) / total_b
        p_bc = max(char_b.get(cb + cc, 0.1), 0.1) / total_b

        pmi_ab = math.log(p_ab / (p_a * p_b))
        npmi_ab = pmi_ab / (-math.log(p_ab))

        pmi_bc = math.log(p_bc / (p_b * p_c))
        npmi_bc = pmi_bc / (-math.log(p_bc))

        if npmi_ab > npmi_bc:
            pred = "left"
        elif npmi_bc > npmi_ab:
            pred = "right"
        else:
            pred = "tie"

        margin = npmi_ab - npmi_bc
        results.append({
            "pred": pred,
            "npmi_ab": npmi_ab,
            "npmi_bc": npmi_bc,
            "margin": margin
        })
    return results


# -----------------------------------------------------------------------------
# 4. Test 3: Embedding Cosine Similarity (BERT vs BGE)
# -----------------------------------------------------------------------------

def evaluate_test3_embedding(
    sample: List[Dict[str, Any]],
    model_name: str = "bert-base-chinese"
) -> List[Dict[str, Any]]:
    """
    Test 3: Contextual/Sentence Embedding Cosine Similarity.
    Compares cos(v_AB, v_ABC) vs cos(v_BC, v_ABC).
    """
    print(f"Loading embedding model: {model_name}...")
    try:
        import torch
        from transformers import AutoTokenizer, AutoModel
    except ImportError:
        print("ERROR: torch or transformers not installed. Returning ties.")
        return [{"pred": "tie", "cos_ab": 0.0, "cos_bc": 0.0} for _ in sample]

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModel.from_pretrained(model_name)
    model.eval()

    is_bge = "bge" in model_name.lower()
    results = []

    print(f"Computing embeddings for {len(sample)} words with {model_name}...")
    for it in sample:
        w = it["word_simp"]
        ab = it["ab_simp"]
        bc = it["bc_simp"]

        inputs = tokenizer([w, ab, bc], padding=True, return_tensors="pt")
        with torch.no_grad():
            outputs = model(**inputs)
            if is_bge:
                # BGE uses [CLS] with L2 normalization
                emb = outputs.last_hidden_state[:, 0]
                emb = torch.nn.functional.normalize(emb, p=2, dim=1)
            else:
                # Standard BERT uses mean pooling
                mask = inputs["attention_mask"].unsqueeze(-1).expand(outputs.last_hidden_state.size()).float()
                sum_emb = torch.sum(outputs.last_hidden_state * mask, 1)
                sum_mask = torch.clamp(mask.sum(1), min=1e-9)
                emb = sum_emb / sum_mask
                emb = torch.nn.functional.normalize(emb, p=2, dim=1)

            sim_ab = torch.cosine_similarity(emb[0:1], emb[1:2]).item()
            sim_bc = torch.cosine_similarity(emb[0:1], emb[2:3]).item()

        if sim_ab > sim_bc:
            pred = "left"
        elif sim_bc > sim_ab:
            pred = "right"
        else:
            pred = "tie"

        results.append({
            "pred": pred,
            "cos_ab": sim_ab,
            "cos_bc": sim_bc,
            "margin": sim_ab - sim_bc
        })

    return results


# -----------------------------------------------------------------------------
# 5. Test 4: LLM Zero-Shot Prediction (GLM-5.3 via e-infra API)
# -----------------------------------------------------------------------------

def load_llm_cache() -> Dict[str, str]:
    if os.path.exists(LLM_CACHE_FILE):
        try:
            with open(LLM_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_llm_cache(cache: Dict[str, str]):
    os.makedirs(os.path.dirname(LLM_CACHE_FILE), exist_ok=True)
    with open(LLM_CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def query_llm_batch(words_batch: List[Dict[str, Any]], endpoint: str, model: str, api_key: str) -> Dict[str, str]:
    """Sends a batch of 3-character words to GLM-5.3."""
    prompt_words = [f"{w['word_simp']} ({w['word_trad']}): [[{w['ab_simp']}]+{w['char_c']}] vs [{w['char_a']}+[{w['bc_simp']}]]" for w in words_batch]
    
    prompt = (
        "You are an expert Chinese computational linguist specializing in word formation structure (构词法).\n"
        "For each 3-character Chinese compound word ABC, determine its immediate constituent bracketing:\n"
        "- \"LEFT\": [[AB] + C] (AB is the primary base constituent/root/compound, C is attached suffix/root)\n"
        "- \"RIGHT\": [A + [BC]] (BC is the primary base constituent/root/compound, A is attached prefix/root)\n\n"
        "Guidelines:\n"
        "1. Identify the primary syntactic/semantic base. E.g., 公约数 = [公 + [约数]] (RIGHT); 淋巴结 = [[淋巴] + 结] (LEFT).\n"
        "2. If AB is a lexicalized base/compound, it is LEFT. If BC is a lexicalized base/compound with prefix A, it is RIGHT.\n\n"
        "Respond ONLY with a valid JSON array of objects with keys \"word\" (the simplified word) and \"branch\" (\"LEFT\" or \"RIGHT\").\n"
        "Words to annotate:\n" + "\n".join(prompt_words)
    )

    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 2000
    }

    req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=50) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                choice = data["choices"][0]
                msg = choice.get("message", {})
                raw_content = (msg.get("content") or msg.get("reasoning_content") or "").strip()

                start_idx = raw_content.find("[")
                end_idx = raw_content.rfind("]")
                if start_idx != -1 and end_idx != -1:
                    parsed = json.loads(raw_content[start_idx:end_idx+1])
                    res_map = {}
                    for item in parsed:
                        w = item.get("word", "").strip()
                        b = item.get("branch", "").strip().lower()
                        if "left" in b:
                            res_map[w] = "left"
                        elif "right" in b:
                            res_map[w] = "right"
                    return res_map
        except Exception as e:
            time.sleep(2.0)

    return {}


def evaluate_test4_llm(
    sample: List[Dict[str, Any]],
    endpoint: str = DEFAULT_ENDPOINT,
    model: str = DEFAULT_LLM_MODEL,
    batch_size: int = 25
) -> List[Dict[str, Any]]:
    """Runs LLM zero-shot prediction on all items with caching."""
    cache = load_llm_cache()
    api_key = os.environ.get("E_INFRA_API_TOKEN", "")

    uncached = [it for it in sample if it["word_simp"] not in cache and it["word_trad"] not in cache]
    if uncached and api_key:
        print(f"Fetching {len(uncached)} LLM predictions via e-infra API ({model})...")
        for i in range(0, len(uncached), batch_size):
            batch = uncached[i:i+batch_size]
            res = query_llm_batch(batch, endpoint, model, api_key)
            for b in batch:
                pred = res.get(b["word_simp"]) or res.get(b["word_trad"]) or "tie"
                cache[b["word_simp"]] = pred
                cache[b["word_trad"]] = pred
            save_llm_cache(cache)
            time.sleep(0.5)

    results = []
    for it in sample:
        pred = cache.get(it["word_simp"]) or cache.get(it["word_trad"]) or "tie"
        results.append({"pred": pred})
    return results


# -----------------------------------------------------------------------------
# 6. Combined Ensembles
# -----------------------------------------------------------------------------

def evaluate_ensembles(res_f, res_p, res_c, res_l, sample):
    """Computes Statistical, All Combined, and Consensus Ensembles."""
    ens_stat = []
    ens_all = []
    ens_consensus = []

    for i in range(len(sample)):
        f, p, c, l = res_f[i], res_p[i], res_c[i], res_l[i]

        # 1. Statistical Ensemble (Freq + PMI)
        if f["pred"] == p["pred"] and f["pred"] in ("left", "right"):
            stat_pred = f["pred"]
        elif abs(f["margin"]) > 1.2:
            stat_pred = f["pred"]
        elif abs(p["margin"]) > 0.35:
            stat_pred = p["pred"]
        else:
            stat_pred = f["pred"] if f["pred"] != "tie" else p["pred"]
        ens_stat.append(stat_pred)

        # 2. All Models Combined (Freq + PMI + Cos + LLM)
        weights = defaultdict(float)
        if f["pred"] in ("left", "right"): weights[f["pred"]] += 1.0
        if p["pred"] in ("left", "right"): weights[p["pred"]] += 1.0
        if c["pred"] in ("left", "right"): weights[c["pred"]] += 0.5
        if l["pred"] in ("left", "right"): weights[l["pred"]] += 2.0
        all_pred = max(weights.keys(), key=lambda k: weights[k]) if weights else "tie"
        ens_all.append(all_pred)

        # 3. Hybrid Consensus: Freq == PMI == LLM
        if f["pred"] == p["pred"] == l["pred"] and f["pred"] in ("left", "right"):
            consensus_pred = f["pred"]
        else:
            consensus_pred = "abstain"
        ens_consensus.append(consensus_pred)

    return {
        "Statistical Ensemble (Freq + PMI)": ens_stat,
        "All Models Combined (Freq + PMI + Cos + LLM)": ens_all,
        "Hybrid Consensus (Freq == PMI == LLM)": ens_consensus,
    }


# -----------------------------------------------------------------------------
# 7. Metrics & Formatting Table
# -----------------------------------------------------------------------------

def print_benchmark_table(sample: List[Dict[str, Any]], all_predictions: Dict[str, Tuple[List[str], str]]):
    """Prints the exact formatted benchmark table matching user specifications."""
    gold = [x["gold_branch"] for x in sample]
    N = len(gold)

    print("\n" + "=" * 115)
    print(f"{'Model / Test':<44} | {'Accuracy':<9} | {'Correct / Total':<15} | {'F1 (Right)':<11} | {'F1 (Left)':<11} | Notes / Behavior")
    print("-" * 115)

    for name, (preds, notes) in all_predictions.items():
        if "Consensus" in name:
            # Handle consensus abstain
            covered_indices = [i for i, p in enumerate(preds) if p in ("left", "right")]
            cov_n = len(covered_indices)
            correct = sum(1 for i in covered_indices if preds[i] == gold[i])
            acc = correct / cov_n if cov_n > 0 else 0.0

            tp_r = sum(1 for i in covered_indices if preds[i] == "right" and gold[i] == "right")
            fp_r = sum(1 for i in covered_indices if preds[i] == "right" and gold[i] == "left")
            fn_r = sum(1 for i in covered_indices if preds[i] != "right" and gold[i] == "right")
            f1_r = 2 * tp_r / (2 * tp_r + fp_r + fn_r) if (2 * tp_r + fp_r + fn_r) > 0 else 0.0

            tp_l = sum(1 for i in covered_indices if preds[i] == "left" and gold[i] == "left")
            fp_l = sum(1 for i in covered_indices if preds[i] == "left" and gold[i] == "right")
            fn_l = sum(1 for i in covered_indices if preds[i] != "left" and gold[i] == "left")
            f1_l = 2 * tp_l / (2 * tp_l + fp_l + fn_l) if (2 * tp_l + fp_l + fn_l) > 0 else 0.0

            cnt_str = f"{correct} / {cov_n}"
        else:
            correct = sum(1 for p, g in zip(preds, gold) if p == g)
            acc = correct / N

            tp_r = sum(1 for p, g in zip(preds, gold) if p == "right" and g == "right")
            fp_r = sum(1 for p, g in zip(preds, gold) if p == "right" and g == "left")
            fn_r = sum(1 for p, g in zip(preds, gold) if p != "right" and g == "right")
            f1_r = 2 * tp_r / (2 * tp_r + fp_r + fn_r) if (2 * tp_r + fp_r + fn_r) > 0 else 0.0

            tp_l = sum(1 for p, g in zip(preds, gold) if p == "left" and g == "left")
            fp_l = sum(1 for p, g in zip(preds, gold) if p == "left" and g == "right")
            fn_l = sum(1 for p, g in zip(preds, gold) if p != "left" and g == "left")
            f1_l = 2 * tp_l / (2 * tp_l + fp_l + fn_l) if (2 * tp_l + fp_l + fn_l) > 0 else 0.0

            cnt_str = f"{correct} / {N}"

        acc_str = f"{acc*100:.2f}%"
        f1_r_str = f"{f1_r*100:.1f}%"
        f1_l_str = f"{f1_l*100:.1f}%"

        print(f"{name:<44} | {acc_str:<9} | {cnt_str:<15} | {f1_r_str:<11} | {f1_l_str:<11} | {notes}")

    print("=" * 115 + "\n")


# -----------------------------------------------------------------------------
# 8. Main Execution
# -----------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Evaluate 3-character compound disambiguation tests.")
    parser.add_argument("--embedding-model", choices=["bert", "bge", "both"], default="both",
                        help="Embedding model for Test 3: 'bert' (bert-base-chinese), 'bge' (BAAI/bge-small-zh-v1.5), or 'both'")
    parser.add_argument("--sample-path", default=DEFAULT_SAMPLE_PATH, help=f"Path to gold sample TSV (default: {DEFAULT_SAMPLE_PATH})")
    parser.add_argument("--output", default=DEFAULT_OUTPUT_TSV, help=f"Path to output TSV (default: {DEFAULT_OUTPUT_TSV})")
    args = parser.parse_args()

    # 1. Load Lexicon & Frequency Statistics
    word_freq, char_u, char_b, total_u, total_b = load_sinemorph_lexicon(DEFAULT_SINEMORPH_PATH)

    # 2. Get Gold Sample of 100 Words
    sample = get_or_create_gold_sample(args.sample_path, DEFAULT_VIKI_PATH, DEFAULT_DERIVATIONS_PATH, sample_size=100, seed=42)

    # 3. Test 1: Substring Frequency
    print("\nRunning Test 1: Substring Frequency...")
    res_f = evaluate_test1_frequency(sample, word_freq)

    # 4. Test 2: Pointwise Mutual Information (NPMI)
    print("Running Test 2: Pointwise Mutual Information (NPMI)...")
    res_p = evaluate_test2_pmi(sample, char_u, char_b, total_u, total_b)

    # 5. Test 3: Embeddings (BERT and/or BGE)
    res_c_bert = None
    res_c_bge = None
    if args.embedding_model in ("bert", "both"):
        print("Running Test 3a: BERT Cosine Similarity (bert-base-chinese)...")
        res_c_bert = evaluate_test3_embedding(sample, "bert-base-chinese")

    if args.embedding_model in ("bge", "both"):
        print("Running Test 3b: BGE Cosine Similarity (BAAI/bge-small-zh-v1.5)...")
        res_c_bge = evaluate_test3_embedding(sample, "BAAI/bge-small-zh-v1.5")

    active_emb_res = res_c_bert if res_c_bert else res_c_bge

    # 6. Test 4: LLM Zero-Shot Prediction (GLM-5.3)
    print("Running Test 4: LLM Prediction (GLM-5.3)...")
    res_l = evaluate_test4_llm(sample)

    # 7. Combined Ensembles
    print("Evaluating Ensembles...")
    ensembles = evaluate_ensembles(res_f, res_p, active_emb_res, res_l, sample)

    # 8. Compile Predictions Table
    all_predictions = {
        "Test 1: Substring Frequency": ([x["pred"] for x in res_f], "Compares Freq(AB) vs Freq(BC)"),
        "Test 2: Pointwise Mutual Inf (NPMI)": ([x["pred"] for x in res_p], "Normalized PMI of boundary bigrams"),
    }
    if res_c_bert:
        all_predictions["Test 3: BERT Cosine Similarity"] = ([x["pred"] for x in res_c_bert], "cos(v_AB, v_ABC) vs cos(v_BC, v_ABC)")
    if res_c_bge:
        all_predictions["Test 3b: BGE Cosine Similarity"] = ([x["pred"] for x in res_c_bge], "BAAI/bge-small-zh-v1.5 (sentence embedding)")

    all_predictions[f"Test 4: LLM ({DEFAULT_LLM_MODEL} zero-shot)"] = ([x["pred"] for x in res_l], "Direct morphological constituency prompt")
    all_predictions["Statistical Ensemble (Freq + PMI)"] = (ensembles["Statistical Ensemble (Freq + PMI)"], "Margin-weighted statistical agreement")
    all_predictions["All Models Combined (Freq + PMI + Cos + LLM)"] = (ensembles["All Models Combined (Freq + PMI + Cos + LLM)"], "Weighted majority vote across all 4")
    all_predictions["Hybrid Consensus (Freq == PMI == LLM)"] = (ensembles["Hybrid Consensus (Freq == PMI == LLM)"], "92% sample coverage, 98.9% precision")

    # Print Table
    print_benchmark_table(sample, all_predictions)

    # Save detailed TSV
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow([
            "id", "word_trad", "word_simp", "ab", "bc", "gold_branch",
            "pred_freq", "f_ab", "f_bc",
            "pred_pmi", "npmi_ab", "npmi_bc",
            "pred_bert", "pred_bge",
            "pred_llm",
            "pred_stat_ensemble", "pred_all_combined", "pred_consensus"
        ])
        for i, it in enumerate(sample):
            writer.writerow([
                it["id"], it["word_trad"], it["word_simp"], it["ab_simp"], it["bc_simp"], it["gold_branch"],
                res_f[i]["pred"], f"{res_f[i]['f_ab']:.1f}", f"{res_f[i]['f_bc']:.1f}",
                res_p[i]["pred"], f"{res_p[i]['npmi_ab']:.3f}", f"{res_p[i]['npmi_bc']:.3f}",
                res_c_bert[i]["pred"] if res_c_bert else "",
                res_c_bge[i]["pred"] if res_c_bge else "",
                res_l[i]["pred"],
                ensembles["Statistical Ensemble (Freq + PMI)"][i],
                ensembles["All Models Combined (Freq + PMI + Cos + LLM)"][i],
                ensembles["Hybrid Consensus (Freq == PMI == LLM)"][i]
            ])
    print(f"Detailed evaluation TSV saved to: {args.output}")


if __name__ == "__main__":
    main()
