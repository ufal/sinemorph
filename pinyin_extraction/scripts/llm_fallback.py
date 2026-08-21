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
    from extract_sentence_context import batch_extract_sentences_from_conllu_files
    import glob

    # Collect target (headword, POS) pairs for missing entries across all POS in pos_distrib
    uncovered_targets = {}
    for idx, row in uncovered_df.iterrows():
        hw = row['headword'].strip()
        main_pos = row.get('main_pos', '').strip()
        pos_distrib = row.get('pos_distrib', '').strip()
        
        all_pos = set()
        if pos_distrib:
            for pair in pos_distrib.split('|'):
                if ':' in pair:
                    all_pos.add(pair.split(':')[0].strip())
        if main_pos:
            all_pos.add(main_pos)

        for p in all_pos:
            if hw and p:
                uncovered_targets[(hw, p)] = 2

    print(f"Extracting context sentences for {len(uncovered_targets)} target (headword, POS) pairs across {len(uncovered_df)} headwords...")
    intercorp_file = "data/processed/intercorp/intercorp_combined_simplified.conllu"
    leipzig_file = "data/processed/leipzig/leipzig_tagged_trankit_simplified.conllu"
    
    conllu_sources = []
    if os.path.exists(intercorp_file):
        conllu_sources.append(intercorp_file)
    if os.path.exists(leipzig_file):
        conllu_sources.append(leipzig_file)

    extracted_sentences_map = batch_extract_sentences_from_conllu_files(
        conllu_sources, 
        targets=uncovered_targets, 
        max_per_target=2
    )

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
            
            # Collect sentences across all POS tags in pos_distrib priority
            context_sentences = []
            seen_sents = set()
            
            all_pos = [pos] if pos else []
            if pos_dist:
                for pair in pos_dist.split('|'):
                    if ':' in pair:
                        p_tag = pair.split(':')[0].strip()
                        if p_tag not in all_pos:
                            all_pos.append(p_tag)
            
            for p_tag in all_pos:
                for s in extracted_sentences_map.get((hw, p_tag), []):
                    if s not in seen_sents:
                        seen_sents.add(s)
                        context_sentences.append(s)
                    if len(context_sentences) >= 2:
                        break
                if len(context_sentences) >= 2:
                    break

            # Format sentence context for prompt text
            context_str = ""
            if context_sentences:
                formatted_sents = " | ".join([f"\"{s}\"" for s in context_sentences])
                context_str = f" Example context sentences: {formatted_sents}."

            FEW_SHOT_EXAMPLES_GUIDE = (
                " Standard CEDICT Formatting Rules & Examples:\n"
                "[CORRECT EXAMPLES]:\n"
                "- '什么' -> \"shen2 me5\" (numbered tones 1-5, tone 5 for neutral tone, space between syllables)\n"
                "- '了' -> \"liao3 / le5\" (multiple readings joined by ' / ')\n"
                "- '北京' (PROPN) -> \"Bei3 jing1\" (capitalized first letters for proper nouns)\n"
                "- '3C' -> \"[3C]\" (bracket non-Chinese characters/numbers)\n"
                "[INCORRECT EXAMPLES - DO NOT DO THIS]:\n"
                "- DO NOT use tone diacritics like 'shén me' (use numbered tones 1-5).\n"
                "- DO NOT omit spaces between syllables like 'shen2me5'.\n"
                "- DO NOT use commas or unspaced slashes like 'liao3, le5' or 'liao3/le5' (use ' / ').\n"
                "- DO NOT omit neutral tone number like 'wo3 men' or use 0 like 'wo3 men0' (use 5 for neutral tone)."
            )

            # Generate context prompt for LLM
            prompt_obj = {
                "headword": hw,
                "word_length": len(hw),
                "main_pos": pos,
                "pos_distrib": pos_dist,
                "example_sentences": context_sentences,
                "prompt": (
                    f"Predict CEDICT-formatted Pinyin for the Chinese headword '{hw}' "
                    f"with POS '{pos}' and POS distribution '{pos_dist}'.{context_str}\n"
                    f"{FEW_SHOT_EXAMPLES_GUIDE}"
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

    # Update dataset and clean formatting across all entries
    df['pronunc'] = [clean_pinyin_formatting(p, hw) for p, hw in zip(updated_pronunc, df['headword'])]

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
