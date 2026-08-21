"""
Phase 1: Extract CEDICT Pinyin Readings for Sinemorph 0.5
-------------------------------------------------------
- Resets column 2 ('pronunc') of sinemorph-0.5.tsv.
- Parses raw CEDICT (data/raw/cedict/cedict_ts.u8) directly to prevent lossy deduplication of readings (e.g. guan3 vs Guan3).
- Cleans raw CEDICT double-bracket artifacts (e.g., [[liao3]] -> liao3).
- Formats syllable spacing for unspaced CEDICT entries (e.g., gong1zi1mao4 -> gong1 zi1 mao4).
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
from tone_converter import format_syllable_spacing, validate_pinyin_capitalization, clean_pinyin_formatting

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
    """Strip stray raw CEDICT bracket artifacts around standard Pinyin and clean formatting."""
    pinyin = pinyin.strip()
    match = re.match(r'^\[+(?P<inner>[a-zA-Z1-5\s:\':-]+)\]+$', pinyin)
    if match:
        pinyin = match.group('inner')
    return clean_pinyin_formatting(pinyin, hw)

def run_cedict_extraction(
    sinemorph_path: str = "sinemorph-0.5.tsv",
    cedict_path: str = "data/raw/cedict/cedict_ts.u8",
    output_path: str = "pinyin_extraction/output/sinemorph_0.5_cedict.tsv"
):
    print("=== Phase 1: CEDICT Pinyin Extraction ===")
    print(f"Loading Sinemorph dataset: {sinemorph_path}")
    df = pd.read_csv(sinemorph_path, sep='\t', dtype=str, keep_default_na=False)
    print(f"Total headwords in Sinemorph: {len(df)}")

    t2s = OpenCC('t2s')
    
    # Map headword -> list of distinct Pinyin readings (preserving case and order)
    cedict_map = {}

    print(f"Indexing raw CEDICT: {cedict_path}")
    if os.path.exists(cedict_path) and cedict_path.endswith('.u8'):
        with open(cedict_path, 'r', encoding='utf-8') as f:
            for line in f:
                if line.startswith("#"):
                    continue
                match = re.match(r"^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/", line)
                if match:
                    trad, simp_raw, pinyin_raw, _ = match.groups()
                    pinyin = clean_pinyin_reading(pinyin_raw)
                    if not pinyin:
                        continue

                    simp = t2s.convert(simp_raw)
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
    else:
        # Fallback to TSV if raw file is not present
        print(f"Raw file not found, falling back to TSV: {cedict_path}")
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

    main_pos_list = df['main_pos'] if 'main_pos' in df.columns else [''] * len(df)

    for hw, pos in zip(df['headword'], main_pos_list):
        readings = cedict_map.get(hw, [])
        if readings:
            joined_pinyin = " / ".join(readings)
            validated_pinyin = validate_pinyin_capitalization(joined_pinyin, pos)
            updated_pronunc.append(validated_pinyin)
            covered_count += 1
            if " / " in validated_pinyin:
                multi_reading_count += 1
            else:
                single_reading_count += 1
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
    parser.add_argument("--cedict", default="data/raw/cedict/cedict_ts.u8", help="Path to input raw cedict_ts.u8")
    parser.add_argument("--output", default="pinyin_extraction/output/sinemorph_0.5_cedict.tsv", help="Output path")
    args = parser.parse_args()

    run_cedict_extraction(args.sinemorph, args.cedict, args.output)
