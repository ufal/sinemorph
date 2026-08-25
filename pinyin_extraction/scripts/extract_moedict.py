"""
Phase 3: Extract Moedict Pinyin Readings for Missing Headwords
--------------------------------------------------------------
- Reads the dataset output from Phase 1 (pinyin_extraction/output/sinemorph_0.5_cedict.tsv).
- For headwords missing Pinyin after CEDICT, searches data/interim/moedict.tsv.
- Converts Moedict tone diacritics to CEDICT numbered format using tone_converter.py.
  * Neutral tone = '5'
  * ü = 'u:' (e.g. lu:4, nu:3)
  * Delimiter = ' / ' (slash)
- Writes updated dataset to pinyin_extraction/output/sinemorph_0.5_moedict.tsv.
"""

import sys
import os
import csv
import re
import pandas as pd
from opencc import OpenCC
from tone_converter import convert_moedict_pinyin, validate_pinyin_capitalization, clean_pinyin_formatting

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Increase CSV limits
maxInt = sys.maxsize
while True:
    try:
        csv.field_size_limit(maxInt)
        break
    except OverflowError:
        maxInt = int(maxInt / 10)

def clean_pinyin_reading(pinyin: str, hw: str = "") -> str:
    """Strip stray raw bracket artifacts around standard Pinyin."""
    pinyin = pinyin.strip()
    match = re.match(r'^\[+(?P<inner>[a-zA-Z1-5\s:\':-]+)\]+$', pinyin)
    if match:
        pinyin = match.group('inner')
    return clean_pinyin_formatting(pinyin, hw)

def run_moedict_extraction(
    cedict_dataset_path: str = "pinyin_extraction/output/sinemorph_0.5_cedict.tsv",
    moedict_path: str = "data/interim/moedict.tsv",
    output_path: str = "pinyin_extraction/output/sinemorph_0.5_moedict.tsv"
):
    print("=== Phase 3: Moedict Extraction & Polyphone Union ===")
    print(f"Loading dataset from Phase 1: {cedict_dataset_path}")
    df = pd.read_csv(cedict_dataset_path, sep='\t', dtype=str, keep_default_na=False)

    t2s = OpenCC('t2s')
    moedict_map = {}

    print(f"Indexing Moedict & Converting Tone Notation: {moedict_path}")
    with open(moedict_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            raw_pinyin = row.get("pinyin", "").strip()
            if not raw_pinyin:
                continue

            simp = row.get("simplified", "").strip()
            trad = row.get("traditional", "").strip()
            keys = set()
            if simp:
                keys.add(simp)
            if trad:
                keys.add(trad)
                keys.add(t2s.convert(trad))

            for k in keys:
                if not k:
                    continue
                converted_pinyin = clean_pinyin_reading(convert_moedict_pinyin(raw_pinyin), k)
                if not converted_pinyin:
                    continue
                if k not in moedict_map:
                    moedict_map[k] = []
                if converted_pinyin not in moedict_map[k]:
                    moedict_map[k].append(converted_pinyin)

    print(f"Indexed {len(moedict_map)} unique headwords from Moedict.")

    cedict_only_count = 0
    moedict_only_count = 0
    both_merged_count = 0
    remaining_uncovered_count = 0

    updated_pronunc = []
    main_pos_list = df['main_pos'] if 'main_pos' in df.columns else [''] * len(df)
    
    for hw, existing_pinyin, pos in zip(df['headword'], df['pronunc'], main_pos_list):
        existing_pinyin = existing_pinyin.strip()
        moe_readings = moedict_map.get(hw, [])

        combined = []
        if existing_pinyin:
            for rd in existing_pinyin.split(" / "):
                rd_clean = clean_pinyin_formatting(rd.strip(), hw)
                if rd_clean and rd_clean not in combined:
                    combined.append(rd_clean)

        if moe_readings:
            for rd in moe_readings:
                rd_clean = clean_pinyin_formatting(rd.strip(), hw)
                if rd_clean and rd_clean not in combined:
                    combined.append(rd_clean)

        if combined:
            joined = " / ".join(combined)
            final_pinyin = clean_pinyin_formatting(validate_pinyin_capitalization(joined, pos), hw)
            updated_pronunc.append(final_pinyin)

            if existing_pinyin and moe_readings:
                both_merged_count += 1
            elif existing_pinyin:
                cedict_only_count += 1
            else:
                moedict_only_count += 1
        else:
            updated_pronunc.append("")
            remaining_uncovered_count += 1

    df['pronunc'] = updated_pronunc

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    print(f"Saving output to: {output_path}")
    df.to_csv(output_path, sep='\t', index=False)

    total_covered = cedict_only_count + moedict_only_count + both_merged_count
    total_len = len(df)

    print("\n--- Moedict Extraction & Merging Metrics ---")
    print(f"Total Headwords:             {total_len}")
    print(f"Covered by CEDICT only:      {cedict_only_count}")
    print(f"Covered by Moedict only:     {moedict_only_count}")
    print(f"Covered by BOTH (Merged):    {both_merged_count}")
    print(f"Combined Coverage:           {total_covered} ({total_covered/total_len*100:.2f}%)")
    print(f"Remaining Uncovered (LLM):   {remaining_uncovered_count} ({remaining_uncovered_count/total_len*100:.2f}%)")
    print("===================================\n")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Extract Moedict Pinyin for missing Sinemorph headwords.")
    parser.add_argument("--cedict-dataset", default="pinyin_extraction/output/sinemorph_0.5_cedict.tsv", help="Path to Phase 1 output dataset")
    parser.add_argument("--moedict", default="data/interim/moedict.tsv", help="Path to input moedict.tsv")
    parser.add_argument("--output", default="pinyin_extraction/output/sinemorph_0.5_moedict.tsv", help="Output path")
    args = parser.parse_args()

    run_moedict_extraction(args.cedict_dataset, args.moedict, args.output)
