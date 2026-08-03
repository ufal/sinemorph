"""
Phase 1: Extract CEDICT Pinyin Readings for Sinemorph 0.5
-------------------------------------------------------
- Resets column 2 ('pronunc') of sinemorph-0.5.tsv.
- Matches headwords against data/interim/cedict.tsv (simplified & converted traditional).
- Cleans raw CEDICT double-bracket artifacts (e.g., [[liao3]] -> liao3).
- Preserves original CEDICT capitalization (e.g., proper nouns, loanwords).
- Joins multiple readings per headword using ' / ' (slash delimiter).
- Outputs result to pinyin_extraction/output/sinemorph_0.5_cedict.tsv.
"""

import sys
import os
import csv
import re
import pandas as pd
from opencc import OpenCC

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
    """Strip stray raw CEDICT bracket artifacts around standard Pinyin, keeping bracketed non-Chinese words."""
    pinyin = pinyin.strip()
    match = re.match(r'^\[+(?P<inner>[a-zA-Z1-5\s:\':]+)\]+$', pinyin)
    if match:
        return match.group('inner')
    return pinyin

def run_cedict_extraction(
    sinemorph_path: str = "sinemorph-0.5.tsv",
    cedict_path: str = "data/interim/cedict.tsv",
    output_path: str = "pinyin_extraction/output/sinemorph_0.5_cedict.tsv"
):
    print("=== Phase 1: CEDICT Pinyin Extraction ===")
    print(f"Loading Sinemorph dataset: {sinemorph_path}")
    df = pd.read_csv(sinemorph_path, sep='\t', dtype=str, keep_default_na=False)
    print(f"Total headwords in Sinemorph: {len(df)}")

    t2s = OpenCC('t2s')
    
    # Map headword -> list of distinct Pinyin readings (preserving case and order)
    cedict_map = {}

    print(f"Indexing CEDICT: {cedict_path}")
    with open(cedict_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            raw_pinyin = row.get("pinyin", "").strip()
            if not raw_pinyin:
                continue

            pinyin = clean_pinyin_reading(raw_pinyin)
            if not pinyin:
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
                if k not in cedict_map:
                    cedict_map[k] = []
                if pinyin not in cedict_map[k]:
                    cedict_map[k].append(pinyin)

    print(f"Indexed {len(cedict_map)} unique headwords from CEDICT.")

    # Populate pronunc column
    updated_pronunc = []
    covered_count = 0
    single_reading_count = 0
    multi_reading_count = 0
    uncovered_count = 0

    for hw in df['headword']:
        readings = cedict_map.get(hw, [])
        if readings:
            joined_pinyin = " / ".join(readings)
            updated_pronunc.append(joined_pinyin)
            covered_count += 1
            if len(readings) == 1:
                single_reading_count += 1
            else:
                multi_reading_count += 1
        else:
            updated_pronunc.append("")
            uncovered_count += 1

    df['pronunc'] = updated_pronunc

    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    print(f"Saving output to: {output_path}")
    df.to_csv(output_path, sep='\t', index=False)

    print("\n--- CEDICT Extraction Metrics ---")
    print(f"Total Headwords:           {len(df)}")
    print(f"Covered by CEDICT:        {covered_count} ({covered_count/len(df)*100:.2f}%)")
    print(f"  - Single Pinyin reading: {single_reading_count} ({single_reading_count/covered_count*100:.2f}% of covered)")
    print(f"  - Multi Pinyin reading:  {multi_reading_count} ({multi_reading_count/covered_count*100:.2f}% of covered)")
    print(f"Uncovered (Missing):      {uncovered_count} ({uncovered_count/len(df)*100:.2f}%)")
    print("===================================\n")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Extract CEDICT Pinyin for Sinemorph headwords.")
    parser.add_argument("--sinemorph", default="sinemorph-0.5.tsv", help="Path to input sinemorph-0.5.tsv")
    parser.add_argument("--cedict", default="data/interim/cedict.tsv", help="Path to input cedict.tsv")
    parser.add_argument("--output", default="pinyin_extraction/output/sinemorph_0.5_cedict.tsv", help="Output path")
    args = parser.parse_args()

    run_cedict_extraction(args.sinemorph, args.cedict, args.output)
