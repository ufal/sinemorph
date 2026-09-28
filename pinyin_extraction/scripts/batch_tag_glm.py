#!/usr/bin/env python3
"""
Production Batch POS Tagging via GLM-5.3 with Intermediate Result Caching
-------------------------------------------------------------------------
Tags remaining unassigned headwords in Sinemorph strictly adhering to Universal Dependencies (UD v2).

Features:
- Uses e-infra GLM-5.3 API with temperature = 0.0.
- Dual lexicographical context (MOEDICT traditional definitions + CC-CEDICT translations).
- Incremental caching via JSONL (resumable at any point).
- Thread-safe concurrent worker pool (default: 3 workers, complying with <= 4 API limit).
- Robust error handling and exponential backoff for network resilience.
"""

import os
import sys
import csv
import json
import time
import re
import urllib.request
import urllib.error
import argparse
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

SINEMORPH_PATH = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")
ROOT_SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
CEDICT_PATH = os.path.join(REPO_ROOT, "data", "interim", "cedict.tsv")
MOEDICT_PATH = os.path.join(REPO_ROOT, "data", "interim", "moedict.tsv")
CACHE_FILE_PATH = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "glm53_pos_cache.jsonl")

# Load environment token
for env_path in [os.path.join(REPO_ROOT, '.env'), os.path.join(SCRIPT_DIR, '..', '.env')]:
    if os.path.exists(env_path):
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                if 'E_INFRA_API_TOKEN' in line and not line.startswith('#'):
                    os.environ['E_INFRA_API_TOKEN'] = line.strip().split('=', 1)[1].strip()

API_TOKEN = os.environ.get("E_INFRA_API_TOKEN", "")
API_URL = "https://llm.ai.e-infra.cz/v1/chat/completions"
MODEL_NAME = "glm-5.3"
VALID_UPOS_REGEX = r'\b(ADJ|ADP|ADV|AUX|CCONJ|DET|INTJ|NOUN|NUM|PART|PRON|PROPN|PUNCT|SCONJ|SYM|VERB|X)\b'

PROMPT_TEMPLATE = """You are an expert Chinese computational lexicographer specializing in Universal Dependencies (UD v2).
Task: Determine the primary lexical citation UPOS tag for the given dictionary entry.

Headword: {headword}
Chinese Definition: {definition_zh}
English Translation: {meaning_en}
Example Sentence: "{example_sentence}"

Universal Dependencies (UD v2) 17 UPOS Guidelines:
- NOUN: nouns, entities, temporal nouns (時候, 今天), classifiers/measure words (個, 條, 名)
- VERB: dynamic verbs, actions, state verbs taking clauses (走, 討論, 發現, 開始)
- ADJ: descriptive adjectives, qualities, attributes (Chinese stative descriptors like 漂亮, 高興, 抱歉, 奇怪, 瘋狂 are ADJ)
- ADV: adverbs modifying verbs/adjectives (很, 也, 經常, 再), onomatopoeias (strictly ADV)
- ADP: prepositions and coverbs introducing prepositional phrases (由於, 在, 從, 對, 向)
- AUX: auxiliary / modal verbs (能, 會, 可以, 應該, 要, 能夠, 必須)
- CCONJ: coordinating conjunctions (和, 與, 但, 而且, 或者, 以及)
- SCONJ: subordinating conjunctions (如果, 雖然, 因為, 即使, 只要)
- PRON: pronouns (我, 你, 他們, 什麼, 哪裡, 自己)
- NUM: numerals, numbers, percentages (一, 三, 第一, 許多, 百分之五十)
- PART: grammatical particles (的, 了, 著, 嗎, 呢)
- INTJ: interjections, exclamations (哎呀, 喂, 哈哈, 哎呦)
- PROPN: proper nouns, names of persons, places, organizations (北京, 孔子, 聯合國, 長江)
- PUNCT: punctuation marks (。, ，, ！, ？, ：, 、)
- SYM: mathematical, currency, unit symbols (％, ℃, ￥, ＋, ＝)
- X: foreign words, unanalyzable acronyms, code-switching tokens (DNA, iPhone, PK)

Few-shot Examples:
- Headword: 漂亮 | Def: [形] 美麗、好看 -> ADJ
- Headword: 討論 | Def: to discuss / to talk over -> VERB
- Headword: 問題 | Def: 事態足以引人研究討論者 -> NOUN
- Headword: 可以 | Def: [助] 表示許可、可能 -> AUX
- Headword: 和   | Def: [連] 與、跟。表示並列 -> CCONJ
- Headword: 如果 | Def: [連] 假使、倘若 -> SCONJ
- Headword: 這   | Def: [代] 指示代名詞 -> DET
- Headword: 哎呀 | Def: [嘆] 嘆詞。表示驚訝 -> INTJ
- Headword: 北京 | Def: 城市名。大陸地區首都 -> PROPN
- Headword: 。   | Def: 句號。標點符號 -> PUNCT
- Headword: ％   | Def: 百分比符號 -> SYM
- Headword: DNA  | Def: 去氧核糖核酸之英文縮寫 -> X

Output ONLY the single uppercase UPOS tag. Nothing else."""


class CacheManager:
    def __init__(self, cache_file: str):
        self.cache_file = cache_file
        self.cache: Dict[str, Dict] = {}
        self.lock = Lock()
        self._load_cache()

    def _load_cache(self):
        if not os.path.exists(self.cache_file):
            return
        with open(self.cache_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        record = json.loads(line)
                        hw = record.get("headword")
                        if hw:
                            self.cache[hw] = record
                    except json.JSONDecodeError:
                        continue

    def get(self, headword: str) -> Optional[Dict]:
        with self.lock:
            return self.cache.get(headword)

    def put(self, headword: str, upos: str, metadata: Dict):
        with self.lock:
            record = {
                "headword": headword,
                "upos": upos,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                **metadata
            }
            self.cache[headword] = record
            with open(self.cache_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()

    def size(self) -> int:
        with self.lock:
            return len(self.cache)


def load_context_dictionaries() -> Tuple[Dict[str, str], Dict[str, str]]:
    """Loads MOEDICT and CEDICT glosses for rich prompt construction."""
    print("Loading dictionary glosses...")
    cedict_map: Dict[str, str] = {}
    if os.path.exists(CEDICT_PATH):
        with open(CEDICT_PATH, 'r', encoding='utf-8') as f:
            for row in csv.DictReader(f, delimiter='\t'):
                t = row.get('traditional', '').strip()
                s = row.get('simplified', '').strip()
                m = row.get('meaning_en', '').strip()
                if t and t not in cedict_map:
                    cedict_map[t] = m
                if s and s not in cedict_map:
                    cedict_map[s] = m

    moedict_map: Dict[str, str] = {}
    if os.path.exists(MOEDICT_PATH):
        with open(MOEDICT_PATH, 'r', encoding='utf-8') as f:
            for row in csv.DictReader(f, delimiter='\t'):
                t = row.get('traditional', '').strip()
                s = row.get('simplified', '').strip()
                m = row.get('meaning_zh', '').strip()
                if t and t not in moedict_map:
                    moedict_map[t] = m
                if s and s not in moedict_map:
                    moedict_map[s] = m

    print(f"Loaded {len(moedict_map):,} MOEDICT definitions and {len(cedict_map):,} CEDICT glosses.")
    return moedict_map, cedict_map


def query_glm53(item: Dict[str, str], max_retries: int = 5) -> Tuple[Optional[str], float, Optional[str]]:
    """Queries GLM-5.3 with temperature=0.0 and robust backoff."""
    prompt = PROMPT_TEMPLATE.format(**item)
    payload = {
        "model": MODEL_NAME,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 300
    }

    req_data = json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {API_TOKEN}",
        "Content-Type": "application/json"
    }

    t0 = time.perf_counter()
    for attempt in range(1, max_retries + 1):
        try:
            req = urllib.request.Request(API_URL, data=req_data, headers=headers)
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                msg = data["choices"][0]["message"]
                content = (msg.get("content") or "").strip().upper()
                reasoning = (msg.get("reasoning_content") or "").strip().upper()
                elapsed = time.perf_counter() - t0

                # 1. Match in content
                m = re.search(VALID_UPOS_REGEX, content)
                if m:
                    return m.group(1), elapsed, None

                # 2. Fallback to reasoning
                if reasoning:
                    matches = re.findall(VALID_UPOS_REGEX, reasoning)
                    if matches:
                        return matches[-1], elapsed, None

                return "X", elapsed, f"Unparsed: {content[:30]}"
        except urllib.error.HTTPError as e:
            if attempt == max_retries:
                elapsed = time.perf_counter() - t0
                return None, elapsed, f"HTTPError {e.code}"
            time.sleep(1.5 * attempt)
        except Exception as e:
            if attempt == max_retries:
                elapsed = time.perf_counter() - t0
                return None, elapsed, f"Error: {str(e)[:30]}"
            time.sleep(1.5 * attempt)

    elapsed = time.perf_counter() - t0
    return None, elapsed, "Max retries exceeded"


def tag_single_headword(
    row: Dict[str, str],
    moedict_map: Dict[str, str],
    cedict_map: Dict[str, str],
    cache: CacheManager
) -> Tuple[str, Optional[str], float, bool]:
    """Processes a single headword, consulting cache first."""
    hw = row["headword"]

    # Check cache
    cached = cache.get(hw)
    if cached and cached.get("upos"):
        return hw, cached["upos"], 0.0, True

    # Assemble context
    def_zh = moedict_map.get(hw, "")
    def_en = cedict_map.get(hw, "")
    pronunc = row.get("pronunc", "")

    item = {
        "headword": hw,
        "definition_zh": def_zh,
        "meaning_en": def_en,
        "example_sentence": ""
    }

    upos, elapsed, err = query_glm53(item)

    if upos:
        cache.put(hw, upos, {
            "pronunc": pronunc,
            "definition_zh": def_zh,
            "meaning_en": def_en,
            "latency": round(elapsed, 3)
        })
        return hw, upos, elapsed, False
    else:
        return hw, None, elapsed, False


def main():
    parser = argparse.ArgumentParser(description="Batch tag headwords using GLM-5.3 with caching.")
    parser.add_argument("--workers", type=int, default=3, help="Number of concurrent workers (default: 3).")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit on number of items to process.")
    parser.add_argument("--apply", action="store_true", help="Apply cached tags to final TSV files.")
    parser.add_argument("--status", action="store_true", help="Print current cache status and progress.")
    args = parser.parse_args()

    if not API_TOKEN and not args.status and not args.apply:
        print("Error: E_INFRA_API_TOKEN environment variable is not set.")
        sys.exit(1)

    cache = CacheManager(CACHE_FILE_PATH)
    print(f"Cache loaded: {cache.size():,} items previously processed in {CACHE_FILE_PATH}")

    if args.status:
        # Just report cache contents
        upos_counts = {}
        with open(CACHE_FILE_PATH, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    pos = rec.get("upos", "UNKNOWN")
                    upos_counts[pos] = upos_counts.get(pos, 0) + 1
        print("Current Cache UPOS Distribution:")
        for pos, count in sorted(upos_counts.items(), key=lambda x: -x[1]):
            print(f"  {pos:6}: {count:5,d}")
        return

    # Load Sinemorph rows that need tagging
    all_rows = []
    missing_rows = []
    with open(SINEMORPH_PATH, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        fieldnames = reader.fieldnames
        for r in reader:
            all_rows.append(r)
            if not r['main_pos'].strip():
                missing_rows.append(r)

    total_missing = len(missing_rows)
    print(f"Total headwords in Sinemorph: {len(all_rows):,}")
    print(f"Headwords missing UPOS tags: {total_missing:,}")

    # Determine remaining un-cached items
    pending_rows = [r for r in missing_rows if not cache.get(r['headword'])]
    print(f"Pending to tag (not yet in cache): {len(pending_rows):,}")

    if args.limit:
        pending_rows = pending_rows[:args.limit]
        print(f"Applying limit: processing {len(pending_rows):,} items.")

    if not pending_rows:
        print("All target headwords are already cached!")
        if args.apply:
            apply_cache_to_tsv(all_rows, fieldnames, cache)
        return

    moedict_map, cedict_map = load_context_dictionaries()

    print("\n" + "=" * 80)
    print(f"STARTING BATCH TAGGING WITH GLM-5.3 (Workers: {args.workers}, Temperature: 0.0)")
    print("=" * 80)

    completed_count = 0
    total_to_process = len(pending_rows)
    t_start = time.time()

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        future_to_row = {
            executor.submit(tag_single_headword, row, moedict_map, cedict_map, cache): row
            for row in pending_rows
        }

        for future in as_completed(future_to_row):
            completed_count += 1
            hw, upos, elapsed, was_cached = future.result()
            pct = (completed_count / total_to_process) * 100

            if upos:
                status_str = f"{upos:5}"
            else:
                status_str = "FAILED"

            if completed_count <= 20 or completed_count % 10 == 0 or completed_count == total_to_process:
                rate = completed_count / (time.time() - t_start)
                eta_s = (total_to_process - completed_count) / rate if rate > 0 else 0
                eta_min = eta_s / 60
                print(f"[{completed_count:4d}/{total_to_process:4d} ({pct:5.1f}%)] {hw:8} -> {status_str} "
                      f"({elapsed:4.2f}s) | Rate: {rate:4.2f} w/s | ETA: {eta_min:4.1f}m")
                sys.stdout.flush()

    print("\n" + "=" * 80)
    print(f"BATCH RUN FINISHED. Total processed in this run: {completed_count}")
    print(f"Total entries in cache now: {cache.size():,}")
    print("=" * 80)

    if args.apply:
        apply_cache_to_tsv(all_rows, fieldnames, cache)


def apply_cache_to_tsv(all_rows: List[Dict], fieldnames: List[str], cache: CacheManager):
    """Applies cached predictions into Sinemorph deliverable TSVs."""
    print("\nApplying cached predictions to Sinemorph TSVs...")
    applied_count = 0

    for r in all_rows:
        if not r['main_pos'].strip():
            cached = cache.get(r['headword'])
            if cached and cached.get('upos'):
                pos = cached['upos']
                r['main_pos'] = pos
                r['pos_distrib'] = f"{pos}:1.0"
                applied_count += 1

    print(f"Applied {applied_count:,} predicted UPOS tags.")

    # Write to SINEMORPH_PATH
    temp_final = SINEMORPH_PATH + ".tmp"
    with open(temp_final, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter='\t')
        writer.writeheader()
        writer.writerows(all_rows)
    os.replace(temp_final, SINEMORPH_PATH)
    print(f"Updated {SINEMORPH_PATH}")

    # Synchronize to ROOT_SINEMORPH_PATH
    temp_root = ROOT_SINEMORPH_PATH + ".tmp"
    with open(temp_root, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter='\t')
        writer.writeheader()
        writer.writerows(all_rows)
    os.replace(temp_root, ROOT_SINEMORPH_PATH)
    print(f"Updated {ROOT_SINEMORPH_PATH}")


if __name__ == "__main__":
    main()
