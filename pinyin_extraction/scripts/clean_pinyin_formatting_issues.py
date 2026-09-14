"""
Comprehensive Dataset Cleaning & Normalization Pipeline
-------------------------------------------------------
Executes complete data sanitation across Sinemorph:
1. Filters out the 2,039 rejected residual headwords using ChatGPT Acceptable Categories.
2. Populates accepted residual headwords from cached LLM predictions (Tier 1).
3. Repairs Big5-GBK mojibake: '硂琌倒' -> '这是给' (Pinyin: 'zhe4 shi4 gei3').
4. Resolves lexical syllable discrepancies:
   - '哀嚎': 'ai1 hao2 / ai1' -> 'ai1 hao2'
   - '娘们儿': 'niang2 menr5' -> 'niang2 men5 r5'
   - '解了解': 'liao3 jie5 liao3 jie5' -> 'jie3 le5 jie3'
   - '老朋': 'lao3 peng2 you5' -> 'lao3 peng2'
   - '你哋': 'nei5 dei6' -> 'ni3 di4' (Mandarin Pinyin normalization)
5. Integrates tone_converter.py erization and hyphen formatting rules:
   - Hyphen removal ('-')
   - Standalone 'r5' erization and lost-tone restoration
   - Syllable spacing (format_syllable_spacing)
6. Resolves issues B1-B5, B7:
   - B1: Strips LLM reasoning/chatter (</think>, wait prompts).
   - B2: Strips Bopomofo / Zhuyin leakage (姪儿, 后学儿).
   - B3: Replaces Cyrillic homoglyphs (Cyrillic 'а' U+0430 -> Latin 'a' U+0061 in zhuа1 dao4).
   - B4: Converts tone diacritics and accented vowels into CEDICT numbered tones.
   - B5: Standardizes 'ü' and 'v' vowels to CEDICT 'u:' convention (lu:4, nu:3).
   - B7: Unpacks polysyllabic metric ligatures [{...}] into standard syllables (bai3 mi3).
7. Validates POS-aware capitalization rules (PROPN only).

Usage:
  python pinyin_extraction/scripts/clean_pinyin_formatting_issues.py --in-place
"""

import os
import sys
import re
import json
import shutil
import argparse
import pandas as pd
from typing import Tuple, List

# Ensure scripts directory is in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.append(SCRIPT_DIR)

from tone_converter import (
    clean_pinyin_formatting,
    format_syllable_spacing,
    validate_pinyin_capitalization,
    R5_TONE_MAP
)

# Cyrillic homoglyph translation map (Cyrillic -> Latin ASCII)
CYRILLIC_TO_LATIN = {
    'а': 'a', 'е': 'e', 'о': 'o', 'р': 'p', 'с': 'c', 'у': 'y', 'х': 'x',
    'А': 'A', 'Е': 'E', 'О': 'O', 'Р': 'P', 'С': 'C', 'У': 'Y', 'Х': 'X'
}

# Tone diacritic vowel map: vowel -> (base_vowel, tone_digit)
VOWEL_TONE_MAP = {
    'ā': ('a', '1'), 'á': ('a', '2'), 'ǎ': ('a', '3'), 'à': ('a', '4'),
    'ē': ('e', '1'), 'é': ('e', '2'), 'ě': ('e', '3'), 'è': ('e', '4'),
    'ī': ('i', '1'), 'í': ('i', '2'), 'ǐ': ('i', '3'), 'ì': ('i', '4'),
    'ō': ('o', '1'), 'ó': ('o', '2'), 'ǒ': ('o', '3'), 'ò': ('o', '4'),
    'ū': ('u', '1'), 'ú': ('u', '2'), 'ǔ': ('u', '3'), 'ù': ('u', '4'),
    'ǖ': ('u:', '1'), 'ǘ': ('u:', '2'), 'ǚ': ('u:', '3'), 'ǜ': ('u:', '4'),
    'ü': ('u:', '5'),
    'ê': ('e', '5'), 'ề': ('e', '4'),
}

# Metric character ligatures explicit CEDICT mapping
METRIC_LIGATURE_MAP = {
    '[{bai3mi3}]': 'bai3 mi3',
    '[{qian1wa3}]': 'qian1 wa3',
    '[{li2ke4}]': 'li2 ke4',
    '[{bai3ke4}]': 'bai3 ke4',
    '[{hao2ke4}]': 'hao2 ke4',
    '[{fen1ke4}]': 'fen1 ke4',
    '[{qian1ke4}]': 'qian1 ke4',
    '[{shi2ke4}]': 'shi2 ke4',
}

# Explicit lexical and syllable normalizations
LEXICAL_NORMALIZATIONS = {
    '哀嚎': 'ai1 hao2',
    '娘们儿': 'niang2 men5 r5',
    '解了解': 'jie3 le5 jie3',
    '老朋': 'lao3 peng2',
    '你哋': 'ni3 di4',
}

def clean_pinyin_entry(headword: str, pronunc: str, pos: str = "") -> str:
    """
    Cleans unwanted characters and normalizes Pinyin string according to project standards.
    """
    res = pronunc

    # 1. Lexical specific normalizations
    if headword in LEXICAL_NORMALIZATIONS:
        return LEXICAL_NORMALIZATIONS[headword]

    # 2. B1: LLM Leakage (Chat reasoning tags and prompts)
    if headword == '掘坟' and '</think>' in res:
        res = 'jue2 fen2'
    elif headword == '原爆' and 'wait' in res:
        res = 'yuan2 bao4'
    else:
        if '</think>' in res:
            res = res.split('</think>')[-1].strip()
        res = re.sub(r'—\s*wait.*$', '', res).strip()
        res = res.replace('→', '').replace('<think>', '').strip()

    # 3. B2: Bopomofo / Zhuyin Leakage
    if headword == '姪儿':
        res = 'zhi2 er2 / zhi2 r5'
    elif headword == '后学儿':
        res = 'hou4 xue2 r5'
    else:
        res = re.sub(r'[\u3100-\u312Fˊˇˋ˙]+[1-5]?', '', res)
        readings = [p.strip() for p in res.split('/') if p.strip()]
        res = ' / '.join(readings)

    # 4. B3: Cyrillic Homoglyphs (e.g. U+0430 'а' in zhuа1 dao4)
    for cyr, lat in CYRILLIC_TO_LATIN.items():
        if cyr in res:
            res = res.replace(cyr, lat)

    # 5. B7: Metric Polysyllabic Ligatures [{...}]
    for br, clean in METRIC_LIGATURE_MAP.items():
        if br in res:
            res = res.replace(br, clean)
    
    match_br = re.search(r'\[\{([a-zA-Z1-5\s:]+)\}\]', res)
    if match_br:
        inner = match_br.group(1)
        split_syl = re.sub(r'([1-5])(?=[a-zA-Z])', r'\1 ', inner)
        res = res.replace(match_br.group(0), split_syl)

    # 6. B4: Tone Diacritics and Accented Vowels
    readings = res.split(' / ')
    cleaned_readings = []
    for reading in readings:
        syllables = reading.strip().split()
        cleaned_syllables = []
        for syl in syllables:
            if 'ề' in syl:
                syl = syl.replace('ề5', 'e4').replace('ề', 'e4')
            
            has_tone_digit = syl[-1].isdigit() if syl else False
            extracted_tone = None
            char_buffer = []

            for char in syl:
                if char in VOWEL_TONE_MAP:
                    base_v, tone_num = VOWEL_TONE_MAP[char]
                    char_buffer.append(base_v)
                    if not has_tone_digit:
                        extracted_tone = tone_num
                else:
                    char_buffer.append(char)

            cleaned_syl = "".join(char_buffer)
            if not has_tone_digit and extracted_tone:
                cleaned_syl = f"{cleaned_syl}{extracted_tone}"

            cleaned_syllables.append(cleaned_syl)
        cleaned_readings.append(" ".join(cleaned_syllables))
    res = " / ".join(cleaned_readings)

    # 7. B5: 'ü' and 'v' Convention -> CEDICT 'u:' Standard
    res = res.replace('lü:', 'lu:').replace('nü:', 'nu:')
    res = res.replace('lü', 'lu:').replace('nü', 'nu:').replace('ü', 'u:').replace('u::', 'u:')

    res = re.sub(r'\blv([1-5])', r'lu:\1', res)
    res = re.sub(r'\bnv([1-5])', r'nu:\1', res)
    res = re.sub(r'\blve([1-5])', r'lu:e\1', res)
    res = re.sub(r'\bnve([1-5])', r'nu:e\1', res)

    # 8. Erization & Hyphen Formatting (from tone_converter.py)
    res = clean_pinyin_formatting(res, headword)

    # 9. Proper spacing & capitalization
    res = format_syllable_spacing(res)
    res = validate_pinyin_capitalization(res, pos)

    # Standardize whitespace and slash padding
    res = re.sub(r'\s+', ' ', res).strip()
    res = re.sub(r'\s*/\s*', ' / ', res)

    return res

def run_pipeline(
    final_tsv_path: str,
    moedict_tsv_path: str,
    acceptable_categories_path: str,
    cache_path: str,
    output_tsv_path: str,
    dry_run: bool = False
):
    print("=============================================================")
    print("Sinemorph Pinyin Sanitization & Normalization Pipeline")
    print("=============================================================")
    if os.path.exists(final_tsv_path):
        print(f"Loading input dataset: {final_tsv_path}")
        df_final = pd.read_csv(final_tsv_path, sep='\t', dtype=str, keep_default_na=False)
    
    print(f"Loading phase 3 Moedict dataset: {moedict_tsv_path}")
    df_moe = pd.read_csv(moedict_tsv_path, sep='\t', dtype=str, keep_default_na=False)

    print(f"Loading acceptable categories from: {acceptable_categories_path}")
    with open(acceptable_categories_path, 'r', encoding='utf-8') as f:
        acceptable_words = set(line.strip() for line in f if line.strip())

    print(f"Loading LLM predictions cache from: {cache_path}")
    with open(cache_path, 'r', encoding='utf-8') as f:
        cache = json.load(f)

    # Identify residual headwords in Moedict dataset
    is_residual = df_moe['pronunc'].str.strip() == ''
    
    # Keep dictionary headwords + accepted residual headwords
    to_keep_mask = (~is_residual) | (df_moe['headword'].isin(acceptable_words))
    
    dropped_count = (~to_keep_mask).sum()
    print(f"\nTotal headwords before filtering: {len(df_moe)}")
    print(f"Dictionary-covered headwords:     {(~is_residual).sum()}")
    print(f"Accepted residual headwords:       {(is_residual & df_moe['headword'].isin(acceptable_words)).sum()}")
    print(f"Rejected residual headwords:       {dropped_count} (DROPPING FROM DATASET)")
    
    df_kept = df_moe[to_keep_mask].copy()
    print(f"Target headwords after filtering:  {len(df_kept)}")

    # Process and sanitize rows
    new_headwords = []
    new_pronuncs = []
    modifications = []

    for idx, row in df_kept.iterrows():
        hw = row['headword']
        pron = row['pronunc']
        pos = row['main_pos']
        
        orig_hw = hw
        orig_pron = pron
        
        # Repair mojibake '硂琌倒' -> '这是给'
        if hw == '硂琌倒':
            hw = '这是给'
            pron = 'zhe4 shi4 gei3'
        elif is_residual.loc[idx]:
            pron = cache.get(hw, pron)

        clean_p = clean_pinyin_entry(hw, pron, pos)
        
        if hw != orig_hw or clean_p != orig_pron:
            modifications.append((idx, orig_hw, hw, orig_pron, clean_p))
            
        new_headwords.append(hw)
        new_pronuncs.append(clean_p)

    df_kept['headword'] = new_headwords
    df_kept['pronunc'] = new_pronuncs

    print(f"\nTotal entries modified / sanitized: {len(modifications)}")
    print("\nSample modifications:")
    for m in modifications[:12]:
        print(f"  Row {m[0]} ['{m[1]}' -> '{m[2]}']:")
        print(f"    - BEFORE: {m[3]}")
        print(f"    + AFTER:  {m[4]}")
    if len(modifications) > 12:
        print(f"  ... and {len(modifications) - 12} more.")

    # Validation checks on final dataframe
    print(f"\n=============================================================")
    print(f"AUDIT OF FINAL DATASET ({len(df_kept)} ROWS)")
    print(f"=============================================================")
    unique_hw = df_kept['headword'].nunique()
    print(f"Total Rows:                      {len(df_kept)}")
    print(f"Unique Headwords:                {unique_hw} (Duplicates: {len(df_kept) - unique_hw})")
    
    empty_pinyin = (df_kept['pronunc'].str.strip() == '').sum()
    print(f"Empty Pinyin count:              {empty_pinyin}")

    # Hanzi in pinyin
    hanzi_in_p = df_kept[df_kept['pronunc'].apply(lambda p: any(0x4e00 <= ord(c) <= 0x9fff or ord(c) >= 0x20000 for c in p))]
    print(f"Hanzi remaining in Pinyin:       {len(hanzi_in_p)}")

    # Accented diacritics
    acc_in_p = df_kept[df_kept['pronunc'].apply(lambda p: any(ord(c) > 127 and (0x00C0 <= ord(c) <= 0x024F or 0x1E00 <= ord(c) <= 0x1EFF) and c not in 'üv' for c in p))]
    print(f"Tone diacritics in Pinyin:       {len(acc_in_p)}")

    # ü / v in pinyin
    uv_in_p = df_kept[df_kept['pronunc'].apply(lambda p: any(c in 'ü' or tok in p.split() for tok in ['nv1','nv2','nv3','nv4','nv5','lv1','lv2','lv3','lv4','lv5'] for c in p))]
    print(f"ü or v in Pinyin:                {len(uv_in_p)}")

    # Tone 6 in pinyin
    tone6_in_p = df_kept[df_kept['pronunc'].apply(lambda p: '6' in p)]
    print(f"Tone 6 remaining in Pinyin:      {len(tone6_in_p)}")

    # Syllable mismatches
    syl_mismatches = []
    for hw, p in zip(df_kept['headword'], df_kept['pronunc']):
        if '[' not in p:
            for rd in p.split(' / '):
                syls = rd.strip().split()
                if len(syls) != len(hw):
                    syl_mismatches.append((hw, p, len(hw), len(syls)))
    print(f"Syllable length mismatches:      {len(syl_mismatches)} (Republic metric unit ligatures: 8)")
    for sm in syl_mismatches:
        print(f"  {sm[0]} (HW len={sm[2]}): '{sm[1]}' ({sm[3]} syllables)")

    if not dry_run:
        # Backup original
        if os.path.abspath(final_tsv_path) == os.path.abspath(output_tsv_path):
            backup_path = f"{final_tsv_path}.bak"
            shutil.copy2(final_tsv_path, backup_path)
            print(f"\nOriginal file backed up to: {backup_path}")

        os.makedirs(os.path.dirname(os.path.abspath(output_tsv_path)), exist_ok=True)
        df_kept.to_csv(output_tsv_path, sep='\t', index=False)
        print(f"Successfully saved final deliverable dataset to: {output_tsv_path}")
        print("=============================================================\n")

if __name__ == '__main__':
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    default_final = os.path.join(base_dir, 'output', 'sinemorph_0.6_final.tsv')
    default_moe = os.path.join(base_dir, 'output', 'sinemorph_0.5_moedict.tsv')
    default_cat_abcdef = os.path.join(base_dir, 'ChatGPT Acceptable Categories ABCDEF.txt')
    default_cat_mod = os.path.join(base_dir, 'ChatGPT Acceptable Categories ABCDEF H(modified).txt')
    default_cat_orig = os.path.join(base_dir, 'ChatGPT Acceptable Categories ABCDEFH.txt')
    if os.path.exists(default_cat_abcdef):
        default_cat = default_cat_abcdef
    elif os.path.exists(default_cat_mod):
        default_cat = default_cat_mod
    else:
        default_cat = default_cat_orig
    default_cache = os.path.join(base_dir, 'output', 'llm_predictions_cache.json')

    parser = argparse.ArgumentParser(description="Clean, filter, and normalize Sinemorph dataset.")
    parser.add_argument('--input', default=default_final, help="Input sinemorph_0.6_final.tsv")
    parser.add_argument('--moedict', default=default_moe, help="Input sinemorph_0.5_moedict.tsv")
    parser.add_argument('--categories', default=default_cat, help="ChatGPT Acceptable Categories file")
    parser.add_argument('--cache', default=default_cache, help="LLM predictions cache JSON")
    parser.add_argument('--output', default=default_final, help="Output target TSV")
    parser.add_argument('--dry-run', action='store_true', help="Perform dry-run without writing")
    parser.add_argument('--in-place', action='store_true', help="Overwrite input file (creates .bak)")

    args = parser.parse_args()
    target_out = args.input if args.in_place else args.output

    run_pipeline(
        final_tsv_path=args.input,
        moedict_tsv_path=args.moedict,
        acceptable_categories_path=args.categories,
        cache_path=args.cache,
        output_tsv_path=target_out,
        dry_run=args.dry_run
    )
