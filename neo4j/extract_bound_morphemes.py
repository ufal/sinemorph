#!/usr/bin/env python3
"""
Extract Bound Morphemes and their Associated Full Words from Moedict
-------------------------------------------------------------------
Identifies all single-character bound morphemes (黏著語素 / 連綿詞) in Moedict
that do not have an independent syntactic Part of Speech and instead redirect
to their associated multi-character compounds (e.g. 參見「...」條).

Examples:
  - 㑩 / 儸 (luo2) -> 儸儸 / 喽啰
  - 蝴 (hu2)       -> 蝴蝶 (húdié)
  - 葡 (pu2)       -> 葡萄 (pútáo)
  - 枇 (pi2)       -> 枇杷 (pípá)
  - 蜘 (zhi1)      -> 蜘蛛 (zhīzhū)
  - 玻 (bo1)       -> 玻璃 (bōlí)
  - 菠 (bo1)       -> 菠菜 (bōcài)

Outputs:
  - neo4j/output/bound_morphemes.tsv
  - neo4j/output/bound_morphemes.json

Usage:
  python neo4j/extract_bound_morphemes.py
  python neo4j/extract_bound_morphemes.py --dry-run
"""

import os
import sys
import csv
import json
import re
import argparse
from collections import defaultdict
from typing import Dict, Any, List, Set, Tuple

current_dir = os.path.dirname(os.path.abspath(__file__))
repo_root = os.path.dirname(current_dir)
sys.path.append(os.path.join(repo_root, "pinyin_extraction", "scripts"))

try:
    from opencc import OpenCC
    t2s = OpenCC('t2s')
except ImportError:
    t2s = None

try:
    from tone_converter import convert_moedict_pinyin
except ImportError:
    print("Error: Could not import tone_converter from pinyin_extraction/scripts.")
    sys.exit(1)

# Mapping of Moedict Chinese bracketed POS tags to Universal POS (UPOS) tags
VALID_UPOS_TAGS = {
    'ADJ', 'ADV', 'INTJ', 'NOUN', 'PROPN', 'VERB',
    'ADP', 'AUX', 'CCONJ', 'DET', 'NUM', 'PART', 'PRON', 'SCONJ',
    'PUNCT', 'SYM', 'X'
}

ZH_TO_UPOS = {
    '名': 'NOUN',
    '動': 'VERB',
    '形': 'ADJ',
    '副': 'ADV',
    '助': 'PART',
    '擬': 'INTJ',
    '代': 'PRON',
    '連': 'CCONJ',
    '歎': 'INTJ',
    '嘆': 'INTJ',
    '介': 'ADP',
    '量': 'NOUN',
    '綴': 'X',
}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract bound morphemes and their associated full compound words from Moedict."
    )
    parser.add_argument(
        "--input",
        default=os.path.join(repo_root, "data", "raw", "moedict", "moedict.csv"),
        help="Path to moedict.csv (default: data/raw/moedict/moedict.csv)"
    )
    parser.add_argument(
        "--sinemorph",
        default=os.path.join(repo_root, "sinemorph-0.6.tsv"),
        help="Path to sinemorph-0.6.tsv for UPOS enrichment (default: sinemorph-0.6.tsv)"
    )
    parser.add_argument(
        "--output-dir",
        default=os.path.join(current_dir, "output"),
        help="Output directory (default: neo4j/output)"
    )
    parser.add_argument(
        "--output-tsv",
        default="bound_morphemes.tsv",
        help="Output TSV filename (default: bound_morphemes.tsv)"
    )
    parser.add_argument(
        "--output-json",
        default="bound_morphemes.json",
        help="Output JSON filename (default: bound_morphemes.json)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print summary without writing files"
    )
    return parser.parse_args()


def load_sinemorph_words(sinemorph_path: str) -> Dict[str, Dict[str, str]]:
    """Loads word UPOS and pronunciations from sinemorph-0.6.tsv."""
    sinemorph_map = {}
    if not os.path.exists(sinemorph_path):
        return sinemorph_map
    print(f"Loading Sinemorph lexicon from {sinemorph_path}...")
    with open(sinemorph_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            hw = row.get("headword", "").strip()
            if hw:
                sinemorph_map[hw] = {
                    "pinyin": row.get("pronunc", "").strip(),
                    "main_pos": row.get("main_pos", "").strip()
                }
    print(f"Loaded {len(sinemorph_map):,} entries from Sinemorph.")
    return sinemorph_map


def extract_compound_words_info(input_path: str, sinemorph_map: Dict[str, Dict[str, str]]) -> Dict[str, Dict[str, Any]]:
    """Builds a lookup index of all multi-character lemmas in Moedict and Sinemorph."""
    print(f"Indexing multi-character words from {input_path}...")
    words_info = {}
    with open(input_path, 'r', encoding='utf-8', errors='ignore') as f:
        reader = csv.DictReader(f)
        for row in reader:
            w = row.get("字詞名", "").strip()
            if not w or len(w) <= 1:
                continue

            raw_pinyin = row.get("漢語拼音", "").strip()
            defn = row.get("釋義", "").strip()

            zh_pos = []
            for p in re.findall(r'\[(.*?)\]', defn):
                for part in re.split(r'[,、/]+', p.strip()):
                    part = part.strip()
                    if part in ZH_TO_UPOS and part not in zh_pos:
                        zh_pos.append(part)

            upos = [ZH_TO_UPOS[p] for p in zh_pos]

            # Detect noun patterns in definition if brackets missing (e.g. 植物名、動物名、地名、人名)
            if not upos:
                if any(tag in defn[:15] for tag in ["植物名", "動物名", "地名", "國名", "人名", "山名", "水名", "省名", "縣名", "市名", "器具名"]):
                    zh_pos.append("名")
                    upos.append("NOUN")

            numbered_pinyin = ""
            if raw_pinyin:
                numbered_pinyin = convert_moedict_pinyin(raw_pinyin).strip()

            simp_w = t2s.convert(w) if t2s else w
            # Check Sinemorph fallback for UPOS
            if not upos and (w in sinemorph_map or simp_w in sinemorph_map):
                sm_match = sinemorph_map.get(simp_w, sinemorph_map.get(w, {}))
                sm_pos = sm_match.get("main_pos", "")
                if sm_pos and sm_pos in VALID_UPOS_TAGS:
                    upos.append(sm_pos)

            entry = {
                "trad_word": w,
                "simp_word": simp_w,
                "pinyin": numbered_pinyin,
                "bopomofo": row.get("注音一式", "").strip(),
                "zh_pos": zh_pos,
                "upos": upos,
                "brief_def": defn.split("\n")[0][:100] if defn else ""
            }

            if w not in words_info:
                words_info[w] = entry
            if simp_w not in words_info:
                words_info[simp_w] = entry

    # Also add words present in Sinemorph but not in Moedict
    for sm_hw, sm_data in sinemorph_map.items():
        if sm_hw not in words_info:
            words_info[sm_hw] = {
                "trad_word": sm_hw,
                "simp_word": sm_hw,
                "pinyin": sm_data.get("pinyin", ""),
                "bopomofo": "",
                "zh_pos": [],
                "upos": [sm_data["main_pos"]] if sm_data.get("main_pos") in VALID_UPOS_TAGS else [],
                "brief_def": ""
            }


    print(f"Indexed {len(words_info):,} compound words.")
    return words_info


def process_bound_morphemes(input_path: str, words_info: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extracts bound morphemes referencing compound words."""
    print(f"Scanning for bound single-character morphemes...")
    results = []

    with open(input_path, 'r', encoding='utf-8', errors='ignore') as f:
        reader = csv.DictReader(f)
        for row in reader:
            w = row.get("字詞名", "").strip()
            if len(w) != 1:
                continue

            defn = row.get("釋義", "").strip()
            # If the entry has its own independent bracketed POS, it is not a pure bound morpheme
            pos_matches = re.findall(r'\[(.*?)\]', defn)
            has_independent_pos = any(
                any(part.strip() in ZH_TO_UPOS for part in re.split(r'[,、/]+', p.strip()))
                for p in pos_matches
            )
            if has_independent_pos:
                continue

            # Look for 參見「...」條 or 參見「...」等條
            ref_matches = re.findall(r'參見「(.*?)」[等]?條', defn)
            if not ref_matches:
                continue

            raw_pinyin = row.get("漢語拼音", "").strip()
            bopomofo = row.get("注音一式", "").strip()
            numbered_pinyin = convert_moedict_pinyin(raw_pinyin).strip() if raw_pinyin else ""

            char_trad = w
            char_simp = t2s.convert(w) if t2s else w

            # A single character might point to multiple words, e.g. 「行行」、「樹行子」
            for ref_block in ref_matches:
                sub_targets = re.findall(r'[^「」、，,;\s]+', ref_block)
                for target_word in sub_targets:
                    target_word = target_word.strip()
                    if not target_word:
                        continue

                    # Lookup target word information
                    winfo = words_info.get(target_word, {})
                    target_simp = t2s.convert(target_word) if t2s else target_word

                    results.append({
                        "character_simp": char_simp,
                        "character_trad": char_trad,
                        "pinyin": numbered_pinyin,
                        "bopomofo": bopomofo,
                        "associated_word_simp": target_simp,
                        "associated_word_trad": target_word,
                        "associated_word_pinyin": winfo.get("pinyin", ""),
                        "associated_word_zh_pos": ",".join(winfo.get("zh_pos", [])),
                        "associated_word_upos": ",".join(winfo.get("upos", [])),
                        "reference_text": defn
                    })

    print(f"Extracted {len(results):,} bound morpheme references.")
    return results


def export_tsv(records: List[Dict[str, Any]], output_path: str):
    """Exports bound morpheme records to a clean TSV file."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    print(f"Writing bound morphemes to TSV: {output_path}...")
    fieldnames = [
        "character_simp",
        "character_trad",
        "pinyin",
        "bopomofo",
        "associated_word_simp",
        "associated_word_trad",
        "associated_word_pinyin",
        "associated_word_zh_pos",
        "associated_word_upos",
        "reference_text"
    ]
    with open(output_path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter='\t')
        writer.writeheader()
        for r in records:
            writer.writerow(r)
    print(f"Successfully wrote {len(records):,} rows to {output_path}.")


def export_json(records: List[Dict[str, Any]], output_path: str):
    """Exports bound morpheme records to a structured JSON file."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    print(f"Writing bound morphemes to JSON: {output_path}...")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    print(f"Successfully wrote JSON to {output_path}.")


def print_showcase(records: List[Dict[str, Any]]):
    """Prints a showcase of representative bound morphemes."""
    print("\n" + "=" * 70)
    print("BOUND MORPHEME SHOWCASE SAMPLES")
    print("=" * 70)
    samples = ['㑩', '蝴', '葡', '枇', '蜘', '蛛', '玻', '菠', '蝙', '蝠', '蜻', '蜓', '蚯', '蚓']
    seen = set()
    for r in records:
        c = r['character_simp']
        if c in samples and c not in seen:
            seen.add(c)
            py = r['pinyin']
            w_s = r['associated_word_simp']
            w_py = r['associated_word_pinyin']
            upos = r['associated_word_upos'] or "Unspecified"
            print(f"  Bound Morpheme: 【{c}】 ({py:6s}) -> Full Word: 【{w_s}】 ({w_py}) | UPOS: {upos}")
    print("=" * 70 + "\n")


def main():
    args = parse_arguments()
    sinemorph_map = load_sinemorph_words(args.sinemorph)
    words_info = extract_compound_words_info(args.input, sinemorph_map)
    records = process_bound_morphemes(args.input, words_info)
    print_showcase(records)

    if args.dry_run:
        print("[DRY RUN] Completed without saving files.")
        return

    tsv_path = os.path.join(args.output_dir, args.output_tsv)
    json_path = os.path.join(args.output_dir, args.output_json)

    export_tsv(records, tsv_path)
    export_json(records, json_path)
    print("Bound morpheme pipeline completed successfully!")


if __name__ == "__main__":
    main()
