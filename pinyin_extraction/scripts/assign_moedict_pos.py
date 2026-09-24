#!/usr/bin/env python3
"""
MOEDICT POS Assignment Engine for Sinemorph
------------------------------------------
Assigns Universal Dependencies UPOS tags to missing headwords in Sinemorph
using MOEDICT single-character mappings, taxonomic category prefixes, and
variant / cross-reference propagation.

Strictly follows Universal Dependencies:
- All onomatopoeias (擬聲詞) are labeled as 'ADV'.
- No 'PHRASE' or 'PROVERB' tags are assigned.

Outputs:
  - An enriched dataset with updated main_pos and pos_distrib columns.
  - Detailed audit logs and statistics.

Usage:
  python pinyin_extraction/scripts/assign_moedict_pos.py --dry-run
  python pinyin_extraction/scripts/assign_moedict_pos.py --output pinyin_extraction/output/sinemorph_0.6_tagged_moedict.tsv
"""

import os
import sys
import csv
import re
import argparse
from collections import defaultdict, Counter
from typing import Dict, Tuple, Optional, Set

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
except ImportError:
    t2s = None

# Script and repo paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

DEFAULT_SINEMORPH = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")
DEFAULT_MOEDICT_RAW = os.path.join(REPO_ROOT, "data", "raw", "moedict", "moedict.csv")
DEFAULT_MOEDICT_INTERIM = os.path.join(REPO_ROOT, "data", "interim", "moedict.tsv")
DEFAULT_MORPHEME_POS = os.path.join(REPO_ROOT, "neo4j", "output", "morpheme_pinyin_pos.tsv")
DEFAULT_BOUND_MORPHS = os.path.join(REPO_ROOT, "data", "interim", "bound_morphs_moedict.tsv")
DEFAULT_PHRASE_BLOCKLIST = os.path.join(REPO_ROOT, "data", "interim", "phrases_and_idioms_to_filter.txt")

VALID_UPOS = {
    'ADJ', 'ADV', 'INTJ', 'NOUN', 'PROPN', 'VERB',
    'ADP', 'AUX', 'CCONJ', 'DET', 'NUM', 'PART', 'PRON', 'SCONJ',
    'PUNCT', 'SYM', 'X'
}

# Prefix classifications
PROPN_PREFIXES = (
    '人名', '地名', '國名', '城市名', '縣名', '河川名', '山名', '湖泊名', '島名',
    '朝代名', '帝號', '鄉鎮名', '州名', '山脈名', '星名', '群島名'
)
NOUN_PREFIXES = (
    '植物名', '動物名', '病名', '書名', '職官名', '樂器名', '武器名', '戲曲劇目',
    '樂曲名', '詞牌名', '曲牌名', '星座名', '量詞'
)


def load_phrases_blocklist(filepath: str) -> Set[str]:
    """Loads headwords identified as phrases or idioms to be filtered out."""
    blocklist = set()
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                blocklist.add(row['headword'].strip())
    return blocklist


def load_morpheme_pos_map(filepath: str) -> Dict[str, str]:
    """Loads character -> primary UPOS from morpheme_pinyin_pos.tsv."""
    char_map = {}
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                c = row['character'].strip()
                upos = row['upos'].strip()
                if c and upos and c not in char_map:
                    first_pos = upos.split(',')[0].strip()
                    if first_pos in VALID_UPOS:
                        char_map[c] = first_pos
    return char_map


def load_bound_morphs_map(filepath: str) -> Dict[str, str]:
    """Loads bound morpheme -> associated word's UPOS from bound_morphs_moedict.tsv."""
    bm_map = {}
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row['character_simp'].strip()
                trad = row['character_trad'].strip()
                upos = row['associated_word_upos'].strip()
                if upos and upos in VALID_UPOS:
                    if simp and simp not in bm_map:
                        bm_map[simp] = upos
                    if trad and trad not in bm_map:
                        bm_map[trad] = upos
    return bm_map


def load_moedict_definitions(raw_path: str, interim_path: str, targets: Set[str]) -> Dict[str, str]:
    """Loads MOEDICT definitions for requested target headwords."""
    definitions = {}

    if os.path.exists(raw_path):
        with open(raw_path, 'r', encoding='utf-8', errors='ignore') as f:
            reader = csv.DictReader(f)
            for row in reader:
                trad = row.get('字詞名', '').strip()
                simp = t2s.convert(trad) if t2s else trad
                defn = row.get('釋義', '').strip()
                if simp in targets and simp not in definitions:
                    definitions[simp] = defn
                if trad in targets and trad not in definitions:
                    definitions[trad] = defn

    if os.path.exists(interim_path):
        with open(interim_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row.get('simplified', '').strip()
                trad = row.get('traditional', '').strip()
                defn = row.get('meaning_zh', '').strip()
                if simp in targets and simp not in definitions:
                    definitions[simp] = defn
                if trad in targets and trad not in definitions:
                    definitions[trad] = defn

    return definitions


def resolve_single_char_pos(
    char: str,
    definition: str,
    morpheme_map: Dict[str, str],
    bound_map: Dict[str, str],
    known_sinemorph: Dict[str, str]
) -> Optional[Tuple[str, str]]:
    """Resolves POS for a single character using variant target or bound morpheme mapping."""
    # 1. Direct match in morpheme POS
    if char in morpheme_map:
        return morpheme_map[char], "morpheme_map_direct"

    # 2. Check variant character definition (「X」的異體字)
    match_var = re.search(r'[「『]([^」』]+)[」』](?:的異體字|。)', definition)
    if match_var:
        target = match_var.group(1).strip()
        target_simp = t2s.convert(target) if t2s else target
        for cand in (target, target_simp):
            if cand in morpheme_map:
                return morpheme_map[cand], f"variant_of_{cand}"
            if cand in known_sinemorph and known_sinemorph[cand] in VALID_UPOS:
                return known_sinemorph[cand], f"variant_sinemorph_{cand}"

    # 3. Check bound morpheme map
    if char in bound_map:
        return bound_map[char], "bound_morpheme_compound"

    # 4. Check reference (參見「X」條)
    match_ref = re.search(r'參見[「『]([^」』]+)[」』]', definition)
    if match_ref:
        target = match_ref.group(1).strip()
        target_simp = t2s.convert(target) if t2s else target
        for cand in (target, target_simp):
            if cand in known_sinemorph and known_sinemorph[cand] in VALID_UPOS:
                return known_sinemorph[cand], f"ref_compound_{cand}"

    return None


def resolve_multi_char_pos(
    headword: str,
    definition: str,
    known_sinemorph: Dict[str, str],
    resolved_in_batch: Dict[str, str]
) -> Optional[Tuple[str, str]]:
    """Resolves POS for multi-character words via taxonomic prefixes and cross-references."""
    if not definition:
        return None

    cleaned_d = re.sub(r'^[1-9]\.\s*|^[（\(][一二三四五1-9][）\)]\s*|^_x000D_\s*', '', definition).strip()

    # 1. Taxonomic Category Prefixes (Solution 3.2)
    # PROPN prefixes
    if any(cleaned_d.startswith(p) for p in PROPN_PREFIXES) or any(f'（{p}）' in cleaned_d[:15] or f'[{p}]' in cleaned_d[:15] for p in PROPN_PREFIXES):
        return 'PROPN', "moedict_propn_prefix"

    # NOUN prefixes
    if any(cleaned_d.startswith(p) for p in NOUN_PREFIXES) or any(f'（{p}）' in cleaned_d[:15] or f'[{p}]' in cleaned_d[:15] for p in NOUN_PREFIXES):
        return 'NOUN', "moedict_noun_prefix"

    # Onomatopoeia strictly mapped to ADV
    if cleaned_d.startswith('擬聲詞') or '（擬聲詞）' in cleaned_d[:15]:
        return 'ADV', "moedict_onomatopoeia_adv"

    # Noun definitional head markers
    if re.search(r'(器具|器皿|的總稱|之稱)[。，]', cleaned_d[:30]):
        return 'NOUN', "moedict_noun_head_marker"

    # 2. Variant / Cross-reference propagation (Solution 3.4)
    ref_patterns = [
        r'(?:「|『)([^」』]+)(?:」|』)(?:的異體字|條|。)',
        r'^(?:同|參見|即|也作|也稱為|簡稱)(?:「|『)([^」』]+)(?:」|』)'
    ]
    for pat in ref_patterns:
        m = re.search(pat, cleaned_d)
        if m:
            target = m.group(1).strip()
            target_simp = t2s.convert(target) if t2s else target
            for cand in (target, target_simp):
                if cand in known_sinemorph and known_sinemorph[cand] in VALID_UPOS:
                    return known_sinemorph[cand], f"moe_ref_{cand}"
                if cand in resolved_in_batch and resolved_in_batch[cand] in VALID_UPOS:
                    return resolved_in_batch[cand], f"moe_ref_chain_{cand}"

    return None


def main():
    parser = argparse.ArgumentParser(description="Assign MOEDICT POS tags to Sinemorph.")
    parser.add_argument("--sinemorph", default=DEFAULT_SINEMORPH, help="Path to input Sinemorph TSV")
    parser.add_argument("--moedict-raw", default=DEFAULT_MOEDICT_RAW, help="Path to raw moedict.csv")
    parser.add_argument("--moedict-interim", default=DEFAULT_MOEDICT_INTERIM, help="Path to interim moedict.tsv")
    parser.add_argument("--morpheme-pos", default=DEFAULT_MORPHEME_POS, help="Path to morpheme_pinyin_pos.tsv")
    parser.add_argument("--bound-morphs", default=DEFAULT_BOUND_MORPHS, help="Path to bound_morphs_moedict.tsv")
    parser.add_argument("--phrases-blocklist", default=DEFAULT_PHRASE_BLOCKLIST, help="Path to phrases blocklist")
    parser.add_argument("--output", default=None, help="Path to save updated TSV (if not dry run)")
    parser.add_argument("--dry-run", action="store_true", help="Print statistics without modifying dataset")
    args = parser.parse_args()

    print("=== MOEDICT POS Assignment Engine ===")
    print(f"Loading Sinemorph dataset: {args.sinemorph}")

    dataset = []
    missing_headwords = set()
    known_sinemorph = {}

    with open(args.sinemorph, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        fieldnames = reader.fieldnames
        for row in reader:
            dataset.append(row)
            hw = row['headword'].strip()
            pos = row.get('main_pos', '').strip()
            if pos and pos in VALID_UPOS:
                known_sinemorph[hw] = pos
            elif not pos:
                missing_headwords.add(hw)

    print(f"Total headwords:               {len(dataset):,}")
    print(f"Already tagged headwords:      {len(known_sinemorph):,}")
    print(f"Missing POS headwords:         {len(missing_headwords):,}")

    # Load auxiliary data
    phrases_blocklist = load_phrases_blocklist(args.phrases_blocklist)
    print(f"Loaded phrase blocklist:       {len(phrases_blocklist):,} entries")

    morpheme_map = load_morpheme_pos_map(args.morpheme_pos)
    print(f"Loaded single-char UPOS map:   {len(morpheme_map):,} entries")

    bound_map = load_bound_morphs_map(args.bound_morphs)
    print(f"Loaded bound morphemes map:    {len(bound_map):,} entries")

    print(f"Loading MOEDICT definitions for {len(missing_headwords):,} headwords...")
    definitions = load_moedict_definitions(args.moedict_raw, args.moedict_interim, missing_headwords)
    print(f"Found MOEDICT definitions for: {len(definitions):,} headwords")

    newly_tagged: Dict[str, Tuple[str, str]] = {}

    # Step 1: Single Characters
    single_char_hw = [hw for hw in missing_headwords if len(hw) == 1]
    for hw in single_char_hw:
        defn = definitions.get(hw, '')
        res = resolve_single_char_pos(hw, defn, morpheme_map, bound_map, known_sinemorph)
        if res:
            newly_tagged[hw] = res

    print(f"\n[Step 1] Single characters tagged: {len(newly_tagged)} / {len(single_char_hw)}")

    # Step 2: Multi-character words
    resolved_in_batch = {hw: tag for hw, (tag, _) in newly_tagged.items()}
    multi_char_hw = [hw for hw in missing_headwords if len(hw) > 1 and hw not in phrases_blocklist]

    for hw in multi_char_hw:
        defn = definitions.get(hw, '')
        res = resolve_multi_char_pos(hw, defn, known_sinemorph, resolved_in_batch)
        if res:
            newly_tagged[hw] = res
            resolved_in_batch[hw] = res[0]

    print(f"[Step 2 & 3] Total newly tagged via MOEDICT: {len(newly_tagged):,}")

    tag_counts = Counter(tag for tag, _ in newly_tagged.values())
    print("\nNewly Assigned UPOS Breakdown:")
    for tag, count in tag_counts.most_common():
        print(f"  - {tag:8}: {count:,}")

    reason_counts = Counter(reason.split('_')[0] for _, reason in newly_tagged.values())
    print("\nResolution Strategy Breakdown:")
    for r, count in reason_counts.most_common():
        print(f"  - {r:20}: {count:,}")

    if args.dry_run or not args.output:
        print("\nDry-run completed. Specify --output to save updated dataset.")
        return

    # Write updated dataset
    print(f"\nWriting updated dataset to: {args.output}...")
    updated_count = 0
    with open(args.output, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter='\t')
        writer.writeheader()
        for row in dataset:
            hw = row['headword'].strip()
            if hw in newly_tagged:
                upos, _ = newly_tagged[hw]
                row['main_pos'] = upos
                row['pos_distrib'] = f"{upos}:1.0"
                updated_count += 1
            writer.writerow(row)

    print(f"Done! Successfully updated {updated_count:,} headwords with MOEDICT POS.")


if __name__ == "__main__":
    main()
