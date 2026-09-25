#!/usr/bin/env python3
"""
Extract Phrases and Idioms for Filtering
---------------------------------------
Identifies multi-word phrases, idioms (chengyu), proverbs, colloquial sayings,
and 歇後語 (allegorical sayings) across Sinemorph, CEDICT, and MOEDICT.

Outputs:
  - data/interim/phrases_and_idioms_to_filter.txt (and in pinyin_extraction/output/)
  A deduplicated TSV file with columns: [headword, reason]
"""

import os
import sys
import csv
import re
from typing import Dict, Set

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
except ImportError:
    t2s = None

# Paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

SINEMORPH_TSV = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")
CEDICT_PROPOSALS = os.path.join(REPO_ROOT, "data", "raw", "cedict", "filter-proposals", "grep-idiom.tsv")
CEDICT_INTERIM = os.path.join(REPO_ROOT, "data", "interim", "cedict.tsv")
MOEDICT_INTERIM = os.path.join(REPO_ROOT, "data", "interim", "moedict.tsv")

OUTPUT_INTERIM = os.path.join(REPO_ROOT, "data", "interim", "phrases_and_idioms_to_filter.txt")
OUTPUT_PINYIN = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "phrases_and_idioms_to_filter.txt")

# Lexical words defining phrase concepts that should NOT be dropped as headwords
EXCLUDE_WORDS = {
    '成语', '成語', '惯用语', '惯用語', '歇后语', '歇後語', 
    '谚语', '諺語', '俗语', '俗語', '俚谚', '俚諺', 
    '格言', '警句', '名言'
}

def extract_phrases() -> Dict[str, str]:
    target_sinemorph = SINEMORPH_TSV + ".bak" if os.path.exists(SINEMORPH_TSV + ".bak") else SINEMORPH_TSV
    if not os.path.exists(target_sinemorph):
        raise FileNotFoundError(f"Sinemorph dataset not found: {target_sinemorph}")

    all_headwords = set()
    sinemorph_pos = {}
    with open(target_sinemorph, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            hw = row['headword'].strip()
            all_headwords.add(hw)
            sinemorph_pos[hw] = row.get('main_pos', '').strip()

    phrases: Dict[str, str] = {}

    # Load previously accumulated blocklist if exists
    for existing_file in (OUTPUT_INTERIM, OUTPUT_PINYIN):
        if os.path.exists(existing_file):
            with open(existing_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f, delimiter='\t')
                for row in reader:
                    hw = row.get('headword', '').strip()
                    reason = row.get('filter_reason', '').strip()
                    if hw:
                        phrases[hw] = reason

    # 1. Existing Sinemorph PHRASE and PROVERB tags
    for hw, pos in sinemorph_pos.items():
        if pos in ('PHRASE', 'PROVERB') and hw not in EXCLUDE_WORDS:
            phrases[hw] = f"sinemorph_{pos.lower()}"

    # 2. CEDICT Idiom Proposals (grep-idiom.tsv)
    if os.path.exists(CEDICT_PROPOSALS):
        with open(CEDICT_PROPOSALS, 'r', encoding='utf-8') as f:
            for line in f:
                parts = line.strip().split('\t')
                if not parts:
                    continue
                trad = parts[0].strip()
                simp = t2s.convert(trad) if t2s else trad
                for cand in (simp, trad):
                    if cand in all_headwords and len(cand) >= 4 and cand not in EXCLUDE_WORDS:
                        if cand not in phrases:
                            phrases[cand] = "cedict_idiom_proposal"

    # 2b. CEDICT Interim Glosses (explicit tags)
    if os.path.exists(CEDICT_INTERIM):
        with open(CEDICT_INTERIM, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row.get('simplified', '').strip()
                trad = row.get('traditional', '').strip()
                meaning = row.get('meaning_en', '').lower()
                if any(tag in meaning for tag in ['(idiom)', '(proverb)', '(saying)', '(set phrase)', 'idiom;', 'proverb;', 'slogan from', 'revolutionary slogan']):
                    for cand in (simp, trad):
                        if cand in all_headwords and len(cand) >= 4 and cand not in EXCLUDE_WORDS:
                            if cand not in phrases:
                                phrases[cand] = "cedict_gloss_idiom"
                elif meaning.endswith('!') and len(simp) >= 4 and any(w in meaning for w in ['shut up', 'who would believe', 'please do not']):
                    for cand in (simp, trad):
                        if cand in all_headwords and cand not in EXCLUDE_WORDS:
                            if cand not in phrases:
                                phrases[cand] = "cedict_sentential_phrase"

    # 3. MOEDICT Explicit Phrase / Saying Markers
    phrase_pattern = re.compile(r'^[（\(](成語|俗語|諺語|歇後語|慣用語)[）\)]|^(成語|俗語|諺語|歇後語|慣用語)[。：，]')
    if os.path.exists(MOEDICT_INTERIM):
        with open(MOEDICT_INTERIM, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row.get('simplified', '').strip()
                trad = row.get('traditional', '').strip()
                meaning = row.get('meaning_zh', '').strip()
                # Clean leading enumeration like 1. or (1)
                cleaned_m = re.sub(r'^[1-9]\.\s*|^[（\(][一二三四五1-9][）\)]\s*', '', meaning)
                match = phrase_pattern.search(cleaned_m)
                if match:
                    tag_name = match.group(1)
                    for cand in (simp, trad):
                        if cand in all_headwords and len(cand) >= 4 and cand not in EXCLUDE_WORDS:
                            if cand not in phrases:
                                phrases[cand] = f"moedict_{tag_name}"

                # 4. Length >= 5 sentential phrases / colloquial idioms in MOEDICT
                for cand in (simp, trad):
                    if cand in all_headwords and len(cand) >= 5 and cand not in EXCLUDE_WORDS:
                        if any(x in cleaned_m for x in ['比喻', '指事情', '的說詞', '似的', '口語說', '表示不贊同']):
                            if cand not in phrases:
                                phrases[cand] = "moedict_len5_sentential_phrase"

    return phrases

def main():
    print("Extracting phrases and idioms across Sinemorph, CEDICT, and MOEDICT...")
    phrases = extract_phrases()
    print(f"Total phrases/idioms identified: {len(phrases):,}")

    from collections import Counter
    reasons = Counter(phrases.values())
    print("\nBreakdown by detection source:")
    for reason, count in reasons.most_common():
        print(f"  - {reason:25}: {count:,}")

    # Write output files
    for out_path in (OUTPUT_INTERIM, OUTPUT_PINYIN):
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f, delimiter='\t')
            writer.writerow(["headword", "filter_reason"])
            for hw, reason in sorted(phrases.items()):
                writer.writerow([hw, reason])
        print(f"Saved {len(phrases):,} entries to: {out_path}")

if __name__ == "__main__":
    main()
