#!/usr/bin/env python3
"""
Extract Morpheme (Character + Pinyin) to POS Mapping from Moedict
-----------------------------------------------------------------
Extracts single-character entries from the Moedict source (data/raw/moedict/moedict.csv),
resolves character variants (Traditional & Simplified via OpenCC), converts tone diacritics
to standard numbered Pinyin, and parses grammatical Part-of-Speech (POS) tags from definitions.

Outputs a standalone reference file in both JSON and TSV formats:
  - (character, pinyin) -> Chinese POS tags (e.g. ['名', '動']) and Universal POS tags (e.g. ['NOUN', 'VERB'])

Usage:
  # Run extraction and generate output files in neo4j/output/:
  python neo4j/extract_pinyin_pos.py

  # Dry run (inspect statistics and samples without writing files):
  python neo4j/extract_pinyin_pos.py --dry-run
"""

import os
import sys
import csv
import json
import re
import argparse
from collections import defaultdict, Counter
from typing import Dict, Any, List, Set, Tuple

# Set up paths for imports
current_dir = os.path.dirname(os.path.abspath(__file__))
repo_root = os.path.dirname(current_dir)
sys.path.append(os.path.join(repo_root, "pinyin_extraction", "scripts"))

try:
    from opencc import OpenCC
    t2s = OpenCC('t2s')
except ImportError:
    print("Warning: opencc is not installed. Running with direct character matching only.")
    t2s = None

try:
    from tone_converter import convert_moedict_pinyin, clean_pinyin_formatting
except ImportError:
    print("Error: Could not import tone_converter from pinyin_extraction/scripts.")
    sys.exit(1)


# Increase CSV field size limit
max_int = sys.maxsize
while True:
    try:
        csv.field_size_limit(max_int)
        break
    except OverflowError:
        max_int = int(max_int / 10)


# The 17 official Universal POS (UPOS) tags defined by Universal Dependencies (UD)
VALID_UPOS_TAGS = {
    'ADJ', 'ADV', 'INTJ', 'NOUN', 'PROPN', 'VERB',
    'ADP', 'AUX', 'CCONJ', 'DET', 'NUM', 'PART', 'PRON', 'SCONJ',
    'PUNCT', 'SYM', 'X'
}

# Mapping of Moedict Chinese bracketed POS tags to Universal POS (UPOS) tags
ZH_TO_UPOS = {
    '名': 'NOUN',       # 名詞 (Noun)
    '動': 'VERB',       # 動詞 (Verb)
    '形': 'ADJ',        # 形容詞 (Adjective)
    '副': 'ADV',        # 副詞 (Adverb)
    '助': 'PART',       # 助詞 (Particle)
    '擬': 'INTJ',       # 擬聲詞 (Onomatopoeia / Interjection)
    '代': 'PRON',       # 代詞 (Pronoun)
    '連': 'CCONJ',      # 連詞 (Conjunction)
    '歎': 'INTJ',       # 歎詞 (Interjection)
    '嘆': 'INTJ',       # 嘆詞 (Interjection)
    '介': 'ADP',        # 介詞 (Preposition / Adposition)
    '量': 'NOUN',       # 量詞 (Classifier / Measure Word -> NOUN in Chinese UD)
    '綴': 'X',          # 詞綴 (Affix: bound morphemes / non-words -> X in UPOS)
}

# Validation: ensure every tag is an official UPOS tag
for zh_tag, upos_val in ZH_TO_UPOS.items():
    assert upos_val in VALID_UPOS_TAGS, f"Invalid UPOS tag '{upos_val}' for Chinese POS '{zh_tag}'"



def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract character + pinyin -> POS mapping from Moedict."
    )
    parser.add_argument(
        "--input",
        default=os.path.join(repo_root, "data", "raw", "moedict", "moedict.csv"),
        help="Path to moedict.csv (default: data/raw/moedict/moedict.csv)"
    )
    parser.add_argument(
        "--output-dir",
        default=os.path.join(current_dir, "output"),
        help="Directory to write output files (default: neo4j/output)"
    )
    parser.add_argument(
        "--output-json",
        default="morpheme_pinyin_pos.json",
        help="JSON output filename (default: morpheme_pinyin_pos.json)"
    )
    parser.add_argument(
        "--output-tsv",
        default="morpheme_pinyin_pos.tsv",
        help="TSV output filename (default: morpheme_pinyin_pos.tsv)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print summary statistics and samples without saving files"
    )
    return parser.parse_args()


def extract_pos_tags(definition_text: str) -> List[str]:
    """Extracts and splits bracketed POS tags from the definition text."""
    if not definition_text:
        return []
    
    matches = re.findall(r'\[(.*?)\]', definition_text)
    tags = []
    for m in matches:
        m = m.strip()
        if not m or len(m) > 10:
            continue
        # Handle compound tags like '代、介' or '代/助'
        parts = re.split(r'[,、/]+', m)
        for part in parts:
            part = part.strip()
            if part in ZH_TO_UPOS:
                if part not in tags:
                    tags.append(part)
    return tags


def process_moedict(input_path: str) -> Tuple[Dict[str, Dict[str, Dict[str, Any]]], Counter]:
    """
    Parses moedict.csv and aggregates POS tags for each (character, pinyin) pairing.
    Returns:
      - character_map: { char: { pinyin: { 'bopomofo': ..., 'zh_pos': [...], 'upos': [...] } } }
      - stats: Counter with extraction metrics
    """
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found at: {input_path}")

    print(f"Reading Moedict from: {input_path}...")
    
    # Internal storage: char -> pinyin -> dict
    char_map = defaultdict(lambda: defaultdict(lambda: {
        'bopomofo': set(),
        'zh_pos': [],
        'upos': []
    }))
    
    pos_freq = Counter()
    total_single_char_rows = 0

    with open(input_path, 'r', encoding='utf-8', errors='ignore') as f:
        reader = csv.DictReader(f)
        for row in reader:
            trad = row.get("字詞名", "").strip()
            if len(trad) != 1:
                continue
            
            raw_pinyin = row.get("漢語拼音", "").strip()
            if not raw_pinyin:
                continue

            total_single_char_rows += 1
            bopomofo = row.get("注音一式", "").strip()
            definition = row.get("釋義", "")

            # Convert diacritic Pinyin to numbered Pinyin
            numbered_pinyin = convert_moedict_pinyin(raw_pinyin).strip()
            if not numbered_pinyin:
                continue

            # Extract POS tags - skip bound morphemes or entries with no POS
            zh_tags = extract_pos_tags(definition)
            if not zh_tags:
                continue

            for tag in zh_tags:
                pos_freq[tag] += 1

            # Prepare forms: Traditional and Simplified
            forms = {trad}
            if t2s:
                simp = t2s.convert(trad)
                if simp:
                    forms.add(simp)

            for char_form in forms:
                entry = char_map[char_form][numbered_pinyin]
                if bopomofo:
                    entry['bopomofo'].add(bopomofo)
                for tag in zh_tags:
                    if tag not in entry['zh_pos']:
                        entry['zh_pos'].append(tag)
                    upos_tag = ZH_TO_UPOS[tag]
                    if upos_tag not in entry['upos']:
                        entry['upos'].append(upos_tag)

    # Convert sets to sorted lists for clean serialization
    final_map = {}
    for char, pinyins in sorted(char_map.items()):
        valid_pinyins = {}
        for py, data in sorted(pinyins.items()):
            if data['zh_pos']:
                valid_pinyins[py] = {
                    'bopomofo': " / ".join(sorted(data['bopomofo'])),
                    'zh_pos': data['zh_pos'],
                    'upos': data['upos']
                }
        if valid_pinyins:
            final_map[char] = valid_pinyins


    print(f"Processed {total_single_char_rows:,} single-character rows.")
    print(f"Indexed {len(final_map):,} unique characters across both Traditional and Simplified forms.")
    return final_map, pos_freq


def export_json(data: Dict[str, Dict[str, Dict[str, Any]]], output_path: str):
    """Exports the character-conditioned mapping to a formatted JSON file."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    print(f"Writing JSON reference to: {output_path}...")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"Successfully wrote {len(data):,} characters to JSON.")


def export_tsv(data: Dict[str, Dict[str, Dict[str, Any]]], output_path: str):
    """Exports the character-conditioned mapping to a TSV file."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    print(f"Writing TSV reference to: {output_path}...")
    with open(output_path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f, delimiter='\t')
        writer.writerow([
            "character",
            "pinyin",
            "bopomofo",
            "zh_pos",
            "upos",
            "is_polyphonic"
        ])

        row_count = 0
        for char, pinyins in sorted(data.items()):
            is_poly = len(pinyins) > 1
            for py, info in sorted(pinyins.items()):
                writer.writerow([
                    char,
                    py,
                    info['bopomofo'],
                    ",".join(info['zh_pos']),
                    ",".join(info['upos']),
                    str(is_poly)
                ])
                row_count += 1

    print(f"Successfully wrote {row_count:,} (character, pinyin) entries to TSV.")


def print_summary_samples(data: Dict[str, Dict[str, Dict[str, Any]]], pos_freq: Counter):
    """Prints diagnostic statistics and showcase sample polyphones."""
    total_chars = len(data)
    poly_chars = {c: p for c, p in data.items() if len(p) > 1}
    total_pairs = sum(len(p) for p in data.values())

    print("\n" + "=" * 65)
    print("EXTRACTION SUMMARY & STATISTICS")
    print("=" * 65)
    print(f"Total Unique Characters Indexed:           {total_chars:7,d}")
    print(f"Total (Character, Pinyin) Morpheme Pairs: {total_pairs:7,d}")
    print(f"Polyphonic Characters (>1 Pinyin reading): {len(poly_chars):7,d} ({len(poly_chars)/total_chars*100:4.1f}%)")

    print("\nPOS Frequency Breakdown in Single Characters:")
    for tag, cnt in pos_freq.most_common():
        upos_tag = ZH_TO_UPOS.get(tag, "UNKNOWN")
        print(f"  [{tag:2s}] ({upos_tag:5s}): {cnt:5,d}")

    print("\n--- Showcase: Polyphonic Characters with Distinct POS ---")
    showcase = ['传', '假', '中', '处', '教', '背', '好', '少', '行', '和', '差', '长']
    for char in showcase:
        if char in data:
            print(f"\n【{char}】 ({len(data[char])} readings):")
            for py, info in sorted(data[char].items()):
                zh_str = ", ".join(f"[{t}]" for t in info['zh_pos']) if info['zh_pos'] else "[None]"
                upos_str = ", ".join(info['upos']) if info['upos'] else "None"
                bpmf = f"({info['bopomofo']})" if info['bopomofo'] else ""
                print(f"   * {py:10s} {bpmf:12s} -> {zh_str:25s} | UPOS: {upos_str}")
    print("=" * 65 + "\n")


def main():
    args = parse_arguments()

    data, pos_freq = process_moedict(args.input)
    print_summary_samples(data, pos_freq)

    if args.dry_run:
        print("[DRY RUN] Completed without writing output files.")
        return

    json_path = os.path.join(args.output_dir, args.output_json)
    tsv_path = os.path.join(args.output_dir, args.output_tsv)

    export_json(data, json_path)
    export_tsv(data, tsv_path)
    print("All exports completed successfully!")


if __name__ == "__main__":
    main()
