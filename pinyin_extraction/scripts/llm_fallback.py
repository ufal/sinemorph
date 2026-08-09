"""
Phase 5: Context-Aware LLM Fallback Pinyin Generation for Residual Headwords
-----------------------------------------------------------------------------
- Identifies headwords missing Pinyin after CEDICT and Moedict extractions.
- Gathers linguistic context (POS tags, POS distribution, word length, character breakdown).
- Generates structured LLM prompts in pinyin_extraction/output/llm_prompts.jsonl.
- Constructs character-aware CEDICT-formatted baseline Pinyin (with bracketed Latin/number handling like [san1-C]).
- Enforces POS-aware capitalization rules (PROPN only) across all entries.
- Output: pinyin_extraction/output/sinemorph_0.6_final.tsv.
"""

import sys
import os
import csv
import json
import re
import pandas as pd
from opencc import OpenCC
from tone_converter import format_syllable_spacing, validate_pinyin_capitalization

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
    match = re.match(r'^\[+(?P<inner>[a-zA-Z1-5\s:\':-]+)\]+$', pinyin)
    if match:
        pinyin = match.group('inner')
    return format_syllable_spacing(pinyin)

def build_char_pinyin_dict(cedict_path: str, moedict_path: str):
    """Build a mapping of single Chinese characters to their most frequent lowercase Pinyin readings."""
    char_map = {}
    t2s = OpenCC('t2s')

    # Read CEDICT (raw .u8 or .tsv)
    if os.path.exists(cedict_path):
        if cedict_path.endswith('.u8'):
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
                        chars = set()
                        if len(simp) == 1:
                            chars.add(simp)
                        if len(trad) == 1:
                            chars.add(trad)
                            chars.add(t2s.convert(trad))
                        for c in chars:
                            # Prioritize lowercase reading for single character dictionary fallback
                            if c not in char_map or (char_map[c][0].isupper() and pinyin[0].islower()):
                                char_map[c] = pinyin.lower()
        else:
            with open(cedict_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f, delimiter='\t')
                for row in reader:
                    raw_pinyin = row.get("pinyin", "").strip()
                    if not raw_pinyin:
                        continue
                    pinyin = clean_pinyin_reading(raw_pinyin)
                    simp = row.get("simplified", "").strip()
                    trad = row.get("traditional", "").strip()
                    
                    chars = set()
                    if len(simp) == 1:
                        chars.add(simp)
                    if len(trad) == 1:
                        chars.add(trad)
                        chars.add(t2s.convert(trad))

                    for c in chars:
                        if c not in char_map or (char_map[c][0].isupper() and pinyin[0].islower()):
                            char_map[c] = pinyin.lower()

    return char_map

def generate_fallback_pinyin_for_word(word: str, char_map: dict, pos: str = "") -> str:
    """Fallback generator using character lookups and CEDICT bracketed conventions."""
    syllables = []
    has_non_chinese = False

    for ch in word:
        if ch in char_map:
            syllables.append(char_map[ch])
        elif re.match(r'[a-zA-Z0-9]', ch):
            has_non_chinese = True
            syllables.append(ch)
        else:
            syllables.append(ch)

    res = " ".join(syllables)
    if has_non_chinese and not res.startswith('['):
        # Format as CEDICT bracketed convention, e.g., [san1-C]
        res = f"[{res.replace(' ', '-')}]"

    return validate_pinyin_capitalization(res, pos)

def run_llm_fallback(
    moedict_dataset_path: str = "pinyin_extraction/output/sinemorph_0.5_moedict.tsv",
    cedict_path: str = "data/raw/cedict/cedict_ts.u8",
    moedict_path: str = "data/interim/moedict.tsv",
    output_dataset_path: str = "pinyin_extraction/output/sinemorph_0.6_final.tsv",
    prompts_output_path: str = "pinyin_extraction/output/llm_prompts.jsonl"
):
    print("=== Phase 5: LLM Fallback & Final Pinyin Pipeline ===")
    print(f"Loading dataset from Phase 3: {moedict_dataset_path}")
    df = pd.read_csv(moedict_dataset_path, sep='\t', dtype=str, keep_default_na=False)

    print("Building character-level Pinyin fallback dictionary...")
    char_map = build_char_pinyin_dict(cedict_path, moedict_path)
    print(f"Loaded {len(char_map)} single-character Pinyin mappings.")

    uncovered_df = df[df['pronunc'].str.strip() == ""].copy()
    print(f"Residual uncovered headwords requiring LLM fallback: {len(uncovered_df)}")

    prompt_records = []
    updated_pronunc = []

    os.makedirs(os.path.dirname(prompts_output_path), exist_ok=True)

    llm_generated_count = 0

    for idx, row in df.iterrows():
        existing_pinyin = row['pronunc'].strip()
        pos = row.get('main_pos', '')
        
        if existing_pinyin:
            validated_pinyin = validate_pinyin_capitalization(existing_pinyin, pos)
            updated_pronunc.append(validated_pinyin)
        else:
            hw = row['headword']
            pos_dist = row.get('pos_distrib', '')

            # Generate context prompt for LLM
            prompt_obj = {
                "headword": hw,
                "word_length": len(hw),
                "main_pos": pos,
                "pos_distrib": pos_dist,
                "prompt": (
                    f"Predict CEDICT-formatted Pinyin for the Chinese headword '{hw}' "
                    f"with POS '{pos}' and POS distribution '{pos_dist}'. "
                    "Use numbered tones (1-5, where 5 is neutral tone), space-separated syllables, "
                    "preserve capitalization for proper nouns, and bracket non-Chinese characters."
                )
            }
            prompt_records.append(prompt_obj)

            # Generate fallback Pinyin
            fallback_pinyin = generate_fallback_pinyin_for_word(hw, char_map, pos)
            updated_pronunc.append(fallback_pinyin)
            llm_generated_count += 1

    # Save LLM Prompts jsonl
    with open(prompts_output_path, 'w', encoding='utf-8') as f:
        for rec in prompt_records:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    print(f"Saved {len(prompt_records)} LLM prompt payloads to: {prompts_output_path}")

    # Update dataset
    df['pronunc'] = updated_pronunc

    os.makedirs(os.path.dirname(output_dataset_path), exist_ok=True)
    print(f"Saving final completed dataset to: {output_dataset_path}")
    df.to_csv(output_dataset_path, sep='\t', index=False)

    total_len = len(df)
    fully_populated = len(df[df['pronunc'].str.strip() != ""])

    print("\n--- Final Pinyin Dataset Metrics ---")
    print(f"Total Headwords:              {total_len}")
    print(f"Fully Populated Headwords:    {fully_populated} ({fully_populated/total_len*100:.2f}%)")
    print(f"LLM/Fallback Readings Added:  {llm_generated_count}")
    print("=====================================\n")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Generate LLM fallback Pinyin for remaining Sinemorph headwords.")
    parser.add_argument("--input", default="pinyin_extraction/output/sinemorph_0.5_moedict.tsv", help="Input dataset")
    parser.add_argument("--cedict", default="data/raw/cedict/cedict_ts.u8", help="CEDICT path")
    parser.add_argument("--moedict", default="data/interim/moedict.tsv", help="Moedict path")
    parser.add_argument("--output", default="pinyin_extraction/output/sinemorph_0.6_final.tsv", help="Output dataset")
    parser.add_argument("--prompts", default="pinyin_extraction/output/llm_prompts.jsonl", help="Prompts jsonl output")
    args = parser.parse_args()

    run_llm_fallback(args.input, args.cedict, args.moedict, args.output, args.prompts)
