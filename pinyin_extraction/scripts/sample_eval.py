"""
Phases 2 & 4: Stratified Evaluation Sampler for Pinyin Extraction
------------------------------------------------------------------
Generates random samples for manual inspection (200 headwords per word length category).
Priority stratification:
1. Category A: Single POS with multiple Pinyin readings
2. Category B: Multiple POS
3. Category C: Other populated headwords (if A + B < 200)

Output sample columns:
[headword, word_length, pronunc, main_pos, pos_distrib, sample_category]
"""

import sys
import os
import csv
import re
import pandas as pd
import numpy as np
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

def load_resource_keys(cedict_path: str = "data/raw/cedict/cedict_ts.u8", moedict_path: str = "data/interim/moedict.tsv"):
    t2s = OpenCC('t2s')
    ced_keys = set()
    moe_keys = set()

    if os.path.exists(cedict_path):
        if cedict_path.endswith('.u8'):
            with open(cedict_path, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('#'):
                        continue
                    m = re.match(r"^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/", line)
                    if m:
                        trad, simp, _, _ = m.groups()
                        ced_keys.add(simp)
                        ced_keys.add(t2s.convert(simp))
                        ced_keys.add(trad)
                        ced_keys.add(t2s.convert(trad))
        else:
            with open(cedict_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f, delimiter='\t')
                for row in reader:
                    simp = row.get('simplified', '').strip()
                    trad = row.get('traditional', '').strip()
                    if simp:
                        ced_keys.add(simp)
                        ced_keys.add(t2s.convert(simp))
                    if trad:
                        ced_keys.add(trad)
                        ced_keys.add(t2s.convert(trad))

    if os.path.exists(moedict_path):
        with open(moedict_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row.get('simplified', '').strip()
                trad = row.get('traditional', '').strip()
                if simp:
                    moe_keys.add(simp)
                    moe_keys.add(t2s.convert(simp))
                if trad:
                    moe_keys.add(trad)
                    moe_keys.add(t2s.convert(trad))

    return ced_keys, moe_keys

def sample_dataset(
    input_tsv: str,
    output_tsv: str,
    stage_name: str = "CEDICT",
    target_per_length: int = 200,
    seed: int = 42,
    cedict_path: str = "data/raw/cedict/cedict_ts.u8",
    moedict_path: str = "data/interim/moedict.tsv"
):
    print(f"=== Sampling Evaluation Set ({stage_name}) ===")
    print(f"Reading dataset: {input_tsv}")
    df = pd.read_csv(input_tsv, sep='\t', dtype=str, keep_default_na=False)

    # Filter to only headwords that have Pinyin populated
    df_pop = df[df['pronunc'].str.strip() != ""].copy()
    print(f"Total populated headwords in dataset: {len(df_pop)}")

    # Load dictionary keys to enforce resource-exclusive sampling
    ced_keys, moe_keys = load_resource_keys(cedict_path, moedict_path)
    stage_upper = stage_name.strip().upper()

    if "BOTH" in stage_upper:
        df_pop = df_pop[df_pop['headword'].apply(lambda h: h in ced_keys and h in moe_keys)].copy()
        print(f"Filtered to headwords originating in BOTH dictionaries: {len(df_pop)}")
    elif "MOE" in stage_upper:
        df_pop = df_pop[df_pop['headword'].apply(lambda h: h in moe_keys and h not in ced_keys)].copy()
        print(f"Filtered to headwords originating ONLY in MOEDICT: {len(df_pop)}")
    elif "CEDICT" in stage_upper:
        df_pop = df_pop[df_pop['headword'].apply(lambda h: h in ced_keys and h not in moe_keys)].copy()
        print(f"Filtered to headwords originating ONLY in CEDICT: {len(df_pop)}")
    elif "LLM" in stage_upper:
        df_pop = df_pop[df_pop['headword'].apply(lambda h: h not in ced_keys and h not in moe_keys)].copy()
        print(f"Filtered to headwords originating ONLY in LLM Fallback: {len(df_pop)}")

    # Add helper columns for length and categorization
    df_pop['char_len'] = df_pop['headword'].apply(len)
    
    def get_len_group(l):
        if l == 1:
            return "1_char"
        elif l == 2:
            return "2_char"
        elif l == 3:
            return "3_char"
        else:
            return "4plus_char"

    df_pop['len_group'] = df_pop['char_len'].apply(get_len_group)

    def get_sample_category(row):
        pos_dist = row.get('pos_distrib', '')
        pronunc = row.get('pronunc', '')
        
        has_multi_pos = '|' in pos_dist or (pos_dist and len(pos_dist.split()) > 1)
        has_multi_pinyin = ' / ' in pronunc

        if not has_multi_pos and has_multi_pinyin:
            return "Cat_A_SinglePOS_MultiPinyin"
        elif has_multi_pos:
            return "Cat_B_MultiPOS"
        else:
            return "Cat_C_SinglePOS_SinglePinyin"

    df_pop['sample_category'] = df_pop.apply(get_sample_category, axis=1)

    sampled_dfs = []
    
    np.random.seed(seed)
    len_groups = ["1_char", "2_char", "3_char", "4plus_char"]

    print("\n--- Stratified Sampling Breakdown ---")
    for lg in len_groups:
        sub_df = df_pop[df_pop['len_group'] == lg]
        if len(sub_df) == 0:
            print(f"Group {lg:10s} -> 0 total items available.")
            continue

        cat_a = sub_df[sub_df['sample_category'] == "Cat_A_SinglePOS_MultiPinyin"]
        cat_b = sub_df[sub_df['sample_category'] == "Cat_B_MultiPOS"]
        cat_c = sub_df[sub_df['sample_category'] == "Cat_C_SinglePOS_SinglePinyin"]

        # Priority sampling order: Cat A -> Cat B -> Cat C
        taken = []
        
        # Take all Cat A up to target
        a_take = min(len(cat_a), target_per_length)
        if a_take > 0:
            taken.append(cat_a.sample(n=a_take, random_state=seed))
        
        rem_needed = target_per_length - a_take

        # Take Cat B up to remaining needed
        b_take = min(len(cat_b), rem_needed) if rem_needed > 0 else 0
        if b_take > 0:
            taken.append(cat_b.sample(n=b_take, random_state=seed))

        rem_needed -= b_take

        # Fill remaining with Cat C
        c_take = min(len(cat_c), rem_needed) if rem_needed > 0 else 0
        if c_take > 0:
            taken.append(cat_c.sample(n=c_take, random_state=seed))

        if taken:
            sampled_group = pd.concat(taken)
        else:
            sampled_group = pd.DataFrame()

        print(f"Group {lg:10s} -> Total Sampled: {len(sampled_group)} (Cat A: {a_take}, Cat B: {b_take}, Cat C: {c_take}) [Available: Cat A={len(cat_a)}, Cat B={len(cat_b)}, Cat C={len(cat_c)}]")
        sampled_dfs.append(sampled_group)

    if sampled_dfs:
        final_sample = pd.concat(sampled_dfs, ignore_index=True)
    else:
        final_sample = pd.DataFrame()

    # Select clean export columns for inspection
    export_cols = ['headword', 'char_len', 'len_group', 'pronunc', 'main_pos', 'pos_distrib', 'sample_category']
    available_cols = [c for c in export_cols if c in final_sample.columns]
    final_sample_export = final_sample[available_cols]

    os.makedirs(os.path.dirname(output_tsv), exist_ok=True)
    final_sample_export.to_csv(output_tsv, sep='\t', index=False)
    print(f"\nSaved evaluation sample ({len(final_sample)} entries) to: {output_tsv}")
    print("=====================================================\n")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Generate evaluation samples for Pinyin extraction.")
    parser.add_argument("--input", required=True, help="Input TSV dataset")
    parser.add_argument("--output", required=True, help="Output evaluation TSV")
    parser.add_argument("--stage", default="CEDICT", help="Stage name (e.g. CEDICT, Moedict, Both, LLM)")
    parser.add_argument("--target", type=int, default=200, help="Samples per length category")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--cedict", default="data/raw/cedict/cedict_ts.u8", help="CEDICT path")
    parser.add_argument("--moedict", default="data/interim/moedict.tsv", help="Moedict path")
    args = parser.parse_args()

    sample_dataset(args.input, args.output, args.stage, args.target, args.seed, args.cedict, args.moedict)
