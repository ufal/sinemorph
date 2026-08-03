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
import pandas as pd
import numpy as np

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

def sample_dataset(
    input_tsv: str,
    output_tsv: str,
    stage_name: str = "CEDICT",
    target_per_length: int = 200,
    seed: int = 42
):
    print(f"=== Sampling Evaluation Set ({stage_name}) ===")
    print(f"Reading dataset: {input_tsv}")
    df = pd.read_csv(input_tsv, sep='\t', dtype=str, keep_default_na=False)

    # Filter to only headwords that have Pinyin populated
    df_pop = df[df['pronunc'].str.strip() != ""].copy()
    print(f"Populated headwords available for sampling: {len(df_pop)}")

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
            print(f"Group {lg}: 0 total items available.")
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

    final_sample = pd.concat(sampled_dfs, ignore_index=True)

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
    parser.add_argument("--stage", default="CEDICT", help="Stage name (e.g. CEDICT, Moedict)")
    parser.add_argument("--target", type=int, default=200, help="Samples per length category")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()

    sample_dataset(args.input, args.output, args.stage, args.target, args.seed)
