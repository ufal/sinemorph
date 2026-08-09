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
from tone_converter import convert_moedict_pinyin, validate_pinyin_capitalization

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

def clean_pinyin_reading(pinyin: str) -> str:
    """Strip stray raw bracket artifacts around standard Pinyin."""
    pinyin = pinyin.strip()
    match = re.match(r'^\[+(?P<inner>[a-zA-Z1-5\s:\':]+)\]+$', pinyin)
    if match:
        return match.group('inner')
    return pinyin

def run_moedict_extraction(
    cedict_dataset_path: str = "pinyin_extraction/output/sinemorph_0.5_cedict.tsv",
    moedict_path: str = "data/interim/moedict.tsv",
    output_path: str = "pinyin_extraction/output/sinemorph_0.5_moedict.tsv"
):
    print("=== Phase 3: Moedict Fallback Extraction ===")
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

            converted_pinyin = clean_pinyin_reading(convert_moedict_pinyin(raw_pinyin))
            if not converted_pinyin:
                continue

            trad = row.get("traditional", "").strip()
            keys = set()
            if trad:
                keys.add(trad)
                keys.add(t2s.convert(trad))

            for k in keys:
                if not k:
                    continue
                if k not in moedict_map:
                    moedict_map[k] = []
                if converted_pinyin not in moedict_map[k]:
                    moedict_map[k].append(converted_pinyin)

    print(f"Indexed {len(moedict_map)} unique headwords from Moedict.")

    cedict_covered_count = 0
    moedict_filled_count = 0
    moedict_single_reading = 0
    moedict_multi_reading = 0
    remaining_uncovered_count = 0

    updated_pronunc = []
    main_pos_list = df['main_pos'] if 'main_pos' in df.columns else [''] * len(df)
    
    for hw, existing_pinyin, pos in zip(df['headword'], df['pronunc'], main_pos_list):
        existing_pinyin = existing_pinyin.strip()
        if existing_pinyin:
            updated_pronunc.append(existing_pinyin)
            cedict_covered_count += 1
        else:
            moe_readings = moedict_map.get(hw, [])
            if moe_readings:
                joined_moe = " / ".join(moe_readings)
                validated_moe = validate_pinyin_capitalization(joined_moe, pos)
                updated_pronunc.append(validated_moe)
                moedict_filled_count += 1
                if " / " in validated_moe:
                    moedict_multi_reading += 1
                else:
                    moedict_single_reading += 1
            else:
                updated_pronunc.append("")
                remaining_uncovered_count += 1

    df['pronunc'] = updated_pronunc

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    print(f"Saving output to: {output_path}")
    df.to_csv(output_path, sep='\t', index=False)

    total_covered = cedict_covered_count + moedict_filled_count
    total_len = len(df)

    print("\n--- Moedict Extraction Metrics ---")
    print(f"Total Headwords:             {total_len}")
    print(f"Covered by CEDICT (Phase 1):  {cedict_covered_count} ({cedict_covered_count/total_len*100:.2f}%)")
    print(f"Newly Covered by Moedict:    {moedict_filled_count} ({moedict_filled_count/total_len*100:.2f}%)")
    print(f"  - Single Pinyin reading:   {moedict_single_reading}")
    print(f"  - Multi Pinyin reading:    {moedict_multi_reading}")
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
