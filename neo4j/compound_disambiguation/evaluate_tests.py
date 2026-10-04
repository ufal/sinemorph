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
DEFAULT_GOLD_474_PATH = os.path.join(SUBPROJECT_DIR, "data", "gold_474.tsv")
DEFAULT_SAMPLE_PATH = os.path.join(SUBPROJECT_DIR, "data", "gold_sample_100.tsv")
DEFAULT_OUTPUT_TSV = os.path.join(SUBPROJECT_DIR, "output", "benchmark_results_474.tsv")
CACHE_DIR = os.path.join(SUBPROJECT_DIR, "cache")
LLM_CACHE_FILE = os.path.join(CACHE_DIR, "llm_cache_474.json")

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


def load_gold_474_cohort(gold_path: str = DEFAULT_GOLD_474_PATH) -> List[Dict[str, Any]]:
    """Loads the 474 gold data (tied compounds where both AB and BC exist in Sinemorph)."""
    print(f"Loading gold 474 cohort from {gold_path}...")
    sample = []
    with open(gold_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            sample.append(r)
    print(f"Loaded {len(sample):,} gold items (Left: {sum(1 for x in sample if x['gold_branch'] == 'left')}, Right: {sum(1 for x in sample if x['gold_branch'] == 'right')}).")
    return sample


def load_viki_available_cohort(viki_path: str, derivations_path: str) -> List[Dict[str, Any]]:
    """Loads all 3-character words from Viki's 6k annotations that are available in Sinemorph
    and not held off (the benchmark cohort of 2,598 items)."""
    print(f"Loading available Viki annotations from {viki_path}...")
    our_derivations = set()
    if os.path.exists(derivations_path):
        with open(derivations_path, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                our_derivations.add(r["compound_headword"])
                if t2s:
                    our_derivations.add(t2s.convert(r["compound_headword"]))

    items = []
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

            items.append({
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
            })
    print(f"Loaded {len(items):,} available Viki gold annotations (Left: {sum(1 for x in items if x['gold_branch'] == 'left')}, Right: {sum(1 for x in items if x['gold_branch'] == 'right')}).")
    return items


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
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = model.to(device)

    # Gather unique texts to embed
    unique_texts = list(set([it["word_simp"] for it in sample] + [it["ab_simp"] for it in sample] + [it["bc_simp"] for it in sample]))
    emb_dict = {}
    batch_size = 256

    print(f"Computing embeddings for {len(unique_texts)} unique strings with {model_name}...")
    with torch.no_grad():
        for i in range(0, len(unique_texts), batch_size):
            batch = unique_texts[i:i + batch_size]
            inputs = tokenizer(batch, padding=True, truncation=True, return_tensors="pt").to(device)
            outputs = model(**inputs)
            if is_bge:
                emb = outputs.last_hidden_state[:, 0]
                emb = torch.nn.functional.normalize(emb, p=2, dim=1)
            else:
                mask = inputs["attention_mask"].unsqueeze(-1).expand(outputs.last_hidden_state.size()).float()
                sum_emb = torch.sum(outputs.last_hidden_state * mask, 1)
                sum_mask = torch.clamp(mask.sum(1), min=1e-9)
                emb = sum_emb / sum_mask
                emb = torch.nn.functional.normalize(emb, p=2, dim=1)

            emb_cpu = emb.cpu().numpy()
            for txt, vec in zip(batch, emb_cpu):
                emb_dict[txt] = vec

    import numpy as np
    results = []
    for it in sample:
        v_abc = emb_dict[it["word_simp"]]
        v_ab = emb_dict[it["ab_simp"]]
        v_bc = emb_dict[it["bc_simp"]]

        sim_ab = float(np.dot(v_ab, v_abc) / (np.linalg.norm(v_ab) * np.linalg.norm(v_abc) + 1e-9))
        sim_bc = float(np.dot(v_bc, v_abc) / (np.linalg.norm(v_bc) * np.linalg.norm(v_abc) + 1e-9))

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

def load_llm_cache(cache_file: Optional[str] = None) -> Dict[str, str]:
    c_path = cache_file if cache_file else LLM_CACHE_FILE
    if os.path.exists(c_path):
        try:
            with open(c_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_llm_cache(cache: Dict[str, str], cache_file: Optional[str] = None):
    c_path = cache_file if cache_file else LLM_CACHE_FILE
    os.makedirs(os.path.dirname(c_path), exist_ok=True)
    with open(c_path, "w", encoding="utf-8") as f:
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
    batch_size: int = 25,
    cache_file: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Runs LLM zero-shot prediction on all items with caching."""
    cache = load_llm_cache(cache_file)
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
            save_llm_cache(cache, cache_file)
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
    """Computes Statistical, Multi-Model, and Consensus Ensembles."""
    ens_stat = []
    ens_all = []
    ens_stat_consensus = []
    ens_hybrid_consensus = []

    for i in range(len(sample)):
        f, p = res_f[i], res_p[i]
        c = res_c[i] if res_c else None
        l = res_l[i] if res_l else None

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

        # 2. Combined Ensemble (with or without LLM)
        weights = defaultdict(float)
        if f["pred"] in ("left", "right"): weights[f["pred"]] += 1.0
        if p["pred"] in ("left", "right"): weights[p["pred"]] += 1.0
        if c and c["pred"] in ("left", "right"): weights[c["pred"]] += 0.5
        if l and l["pred"] in ("left", "right"): weights[l["pred"]] += 2.0
        all_pred = max(weights.keys(), key=lambda k: weights[k]) if weights else "tie"
        ens_all.append(all_pred)

        # 3. Consensus Ensembles
        if f["pred"] == p["pred"] and f["pred"] in ("left", "right"):
            stat_consensus_pred = f["pred"]
        else:
            stat_consensus_pred = "abstain"
        ens_stat_consensus.append(stat_consensus_pred)

        if l:
            # Hybrid Consensus: Freq == PMI == LLM
            if f["pred"] == p["pred"] == l["pred"] and f["pred"] in ("left", "right"):
                hybrid_consensus_pred = f["pred"]
            else:
                hybrid_consensus_pred = "abstain"
            ens_hybrid_consensus.append(hybrid_consensus_pred)

    res = {
        "Statistical Ensemble (Freq + PMI)": ens_stat,
        "Statistical Consensus (Freq == PMI)": ens_stat_consensus,
    }
    if l:
        res["All Models Combined (Freq + PMI + Cos + LLM)"] = ens_all
        res["Hybrid Consensus (Freq == PMI == LLM)"] = ens_hybrid_consensus
    else:
        if c:
            res["Tri-Model Ensemble (Freq + PMI + Cos)"] = ens_all
    return res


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
    parser.add_argument("--cohort", choices=["474", "sample100", "viki_available"], default="474",
                        help="Cohort to evaluate: '474' (the 474 tied compounds gold set), 'sample100' (balanced 100 sample), or 'viki_available' (all 2,598 available Viki annotations in Sinemorph)")
    parser.add_argument("--embedding-model", choices=["bert", "bge", "both", "none"], default="both",
                        help="Embedding model for Test 3: 'bert', 'bge', 'both', or 'none'")
    parser.add_argument("--skip-llm", action="store_true", help="Skip LLM prediction (recommended for full 2,598 cohort)")
    parser.add_argument("--sample-path", default=DEFAULT_SAMPLE_PATH, help=f"Path to gold sample TSV (default: {DEFAULT_SAMPLE_PATH})")
    parser.add_argument("--output", default=None, help="Path to output TSV (defaults to cohort-specific file in output/)")
    args = parser.parse_args()

    # 1. Load Lexicon & Frequency Statistics
    word_freq, char_u, char_b, total_u, total_b = load_sinemorph_lexicon(DEFAULT_SINEMORPH_PATH)

    # 2. Load Evaluation Cohort
    if args.cohort == "474":
        sample = load_gold_474_cohort(DEFAULT_GOLD_474_PATH)
        default_out = os.path.join(SUBPROJECT_DIR, "output", "benchmark_results_474.tsv")
        llm_cache_path = os.path.join(CACHE_DIR, "llm_cache_474.json")
    elif args.cohort == "viki_available":
        sample = load_viki_available_cohort(DEFAULT_VIKI_PATH, DEFAULT_DERIVATIONS_PATH)
        default_out = os.path.join(SUBPROJECT_DIR, "output", "benchmark_results_viki_2598.tsv")
        llm_cache_path = os.path.join(CACHE_DIR, "llm_cache_2598.json")
    else:
        sample = get_or_create_gold_sample(args.sample_path, DEFAULT_VIKI_PATH, DEFAULT_DERIVATIONS_PATH, sample_size=100, seed=42)
        default_out = os.path.join(SUBPROJECT_DIR, "output", "benchmark_results.tsv")
        llm_cache_path = os.path.join(CACHE_DIR, "llm_cache_100.json")

    output_path = args.output if args.output else default_out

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
    res_l = None
    if not args.skip_llm:
        print("Running Test 4: LLM Prediction (GLM-5.3)...")
        res_l = evaluate_test4_llm(sample, cache_file=llm_cache_path)
    else:
        print("Skipping Test 4 (LLM) as requested (--skip-llm).")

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

    all_predictions["Statistical Ensemble (Freq + PMI)"] = (ensembles["Statistical Ensemble (Freq + PMI)"], "Margin-weighted statistical agreement")
    all_predictions["Statistical Consensus (Freq == PMI)"] = (ensembles["Statistical Consensus (Freq == PMI)"], "High-precision statistical agreement (abstain on disagreement)")

    if res_l:
        all_predictions[f"Test 4: LLM ({DEFAULT_LLM_MODEL} zero-shot)"] = ([x["pred"] for x in res_l], "Direct morphological constituency prompt")
        all_predictions["All Models Combined (Freq + PMI + Cos + LLM)"] = (ensembles["All Models Combined (Freq + PMI + Cos + LLM)"], "Weighted majority vote across all 4")
        all_predictions["Hybrid Consensus (Freq == PMI == LLM)"] = (ensembles["Hybrid Consensus (Freq == PMI == LLM)"], "Unanimous agreement across statistical & neural LLM")
    else:
        if "Tri-Model Ensemble (Freq + PMI + Cos)" in ensembles:
            all_predictions["Tri-Model Ensemble (Freq + PMI + Cos)"] = (ensembles["Tri-Model Ensemble (Freq + PMI + Cos)"], "Weighted combination of Freq, PMI, and Cosine")

    # Print Table
    print_benchmark_table(sample, all_predictions)

    # Save detailed TSV
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        header = [
            "id", "word_trad", "word_simp", "ab", "bc", "gold_branch",
            "pred_freq", "f_ab", "f_bc",
            "pred_pmi", "npmi_ab", "npmi_bc",
            "pred_bert", "pred_bge",
            "pred_stat_ensemble", "pred_stat_consensus"
        ]
        if res_l:
            header.extend(["pred_llm", "pred_all_combined", "pred_hybrid_consensus"])
        else:
            if "Tri-Model Ensemble (Freq + PMI + Cos)" in ensembles:
                header.append("pred_tri_ensemble")

        writer.writerow(header)
        for i, it in enumerate(sample):
            row = [
                it["id"], it["word_trad"], it["word_simp"], it["ab_simp"], it["bc_simp"], it["gold_branch"],
                res_f[i]["pred"], f"{res_f[i]['f_ab']:.1f}", f"{res_f[i]['f_bc']:.1f}",
                res_p[i]["pred"], f"{res_p[i]['npmi_ab']:.3f}", f"{res_p[i]['npmi_bc']:.3f}",
                res_c_bert[i]["pred"] if res_c_bert else "",
                res_c_bge[i]["pred"] if res_c_bge else "",
                ensembles["Statistical Ensemble (Freq + PMI)"][i],
                ensembles["Statistical Consensus (Freq == PMI)"][i]
            ]
            if res_l:
                row.extend([
                    res_l[i]["pred"],
                    ensembles["All Models Combined (Freq + PMI + Cos + LLM)"][i],
                    ensembles["Hybrid Consensus (Freq == PMI == LLM)"][i]
                ])
            else:
                if "Tri-Model Ensemble (Freq + PMI + Cos)" in ensembles:
                    row.append(ensembles["Tri-Model Ensemble (Freq + PMI + Cos)"][i])
            writer.writerow(row)
    print(f"Detailed evaluation TSV saved to: {output_path}")


if __name__ == "__main__":
    main()
