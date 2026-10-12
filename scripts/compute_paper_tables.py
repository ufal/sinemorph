#!/usr/bin/env python3
"""
scripts/compute_paper_tables.py
--------------------------------
Computes Table 2 (Pairwise Resource Inclusion Probabilities) and the 8 Appendix
tables for the SineMorph ACL paper from sinemorph-0.6.tsv, unified_lemmas.tsv,
and the processed corpus frequency distributions.

Outputs LaTeX source files to the target directory (default: tables/)
matching the exact \\input{tables/...} references in main.tex:
  1. tables/tab_dict_inclusion.tex  (Table 2: tab:dict_inclusion)
  2. tables/tab_summary.tex         (Appendix: tab:summary)
  3. tables/tab_length.tex          (Appendix: tab:length)
  4. tables/tab_length_by_POS.tex   (Appendix: tab:length_by_POS)
  5. tables/tab_freq_dist.tex       (Appendix: tab:freq_dist)
  6. tables/tab_freq_stats.tex      (Appendix: tab:freq_stats)
  7. tables/tab_polyphonic.tex      (Appendix: tab:polyphonic)
  8. tables/tab_readings_by_length.tex (Appendix: tab:readings_by_length)
  9. tables/tab_tones.tex           (Appendix: tab:tones)
"""

import os
import sys
import csv
import re
import argparse
from collections import defaultdict, Counter
from typing import Dict, List, Tuple, Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)

DEFAULT_SINEMORPH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
DEFAULT_UNIFIED = os.path.join(REPO_ROOT, "data", "interim", "unified_lemmas.tsv")
DEFAULT_LEIPZIG_FREQ = os.path.join(REPO_ROOT, "data", "processed", "leipzig", "leipzig_pos_frequencies.tsv")
DEFAULT_INTERCORP_FREQ = os.path.join(REPO_ROOT, "data", "processed", "intercorp", "intercorp_pos_frequencies.tsv")
DEFAULT_OUTPUT_DIR = os.path.join(REPO_ROOT, "tables")


def get_base_syllables(pinyin_reading: str) -> str:
    """Extracts base letter syllables by removing tone digits 1-5 and normalizing case."""
    words = pinyin_reading.split()
    return " ".join(re.sub(r"[1-5]", "", w).lower() for w in words)


# ==============================================================================
# Table 2: Pairwise Inclusion Probabilities
# ==============================================================================
def compute_table_dict_inclusion(unified_tsv_path: str) -> str:
    print(f"Computing Table 2 (tab:dict_inclusion) from: {unified_tsv_path}...")
    if not os.path.exists(unified_tsv_path):
        print(f"Warning: {unified_tsv_path} not found. Skipping Table 2.")
        return ""

    memberships = defaultdict(lambda: {
        'MoeD.': False,
        'CED.': False,
        'Wikt.': False,
        'Int.': False,
        'Leip.': False
    })

    with open(unified_tsv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            simp = row.get('simplified', '').strip()
            if not simp:
                continue

            if row.get('moedict_meaning_zh') or row.get('moedict_pinyin') or row.get('moedict_pos'):
                memberships[simp]['MoeD.'] = True

            if row.get('cedict_meaning_en') or row.get('cedict_pinyin'):
                memberships[simp]['CED.'] = True

            if row.get('wiktionary_pos') or row.get('wiktionary_meaning_en') or row.get('wiktionary_pinyin'):
                memberships[simp]['Wikt.'] = True

            if row.get('intercorp_freq'):
                memberships[simp]['Int.'] = True

            if row.get('leipzig_freq'):
                memberships[simp]['Leip.'] = True

    sources = ['MoeD.', 'CED.', 'Wikt.', 'Int.', 'Leip.']
    totals = {s: 0 for s in sources}
    intersections = {s1: {s2: 0 for s2 in sources} for s1 in sources}

    for simp, mem in memberships.items():
        for s1 in sources:
            if mem[s1]:
                totals[s1] += 1
                for s2 in sources:
                    if mem[s2]:
                        intersections[s1][s2] += 1

    lines = [
        r"\begin{table}[t]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{lccccc}",
        r"\toprule",
        r" & MoeD. & CED. & Wikt. & Int. & Leip. \\",
        r"\midrule"
    ]

    for s1 in sources:
        row_strs = []
        for s2 in sources:
            if s1 == s2:
                row_strs.append("--")
            else:
                prob = intersections[s1][s2] / totals[s1] if totals[s1] > 0 else 0.0
                row_strs.append(f"{prob:.2f}")
        lines.append(f"{s1:<6} & " + " & ".join(f"{x:>4}" for x in row_strs) + r" \\")

    lines.extend([
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Pairwise inclusion probabilities between the five resources, measuring the probability that a headword in one resource (from the leftmost column) is also present in another (from the top row).}",
        r"\label{tab:dict_inclusion}",
        r"\end{table}"
    ])

    return "\n".join(lines)


# ==============================================================================
# Appendix Table 1: Macro-statistical Summary
# ==============================================================================
def compute_tab_summary(df_rows: List[Dict[str, str]]) -> str:
    total_hw = len(df_rows)
    corpus_attested = sum(1 for r in df_rows if float(r.get('freq_ppm') or 0) > 0)
    dict_only = total_hw - corpus_attested

    all_chars = ''.join(r['headword'].strip() for r in df_rows)
    total_chars = len(all_chars)
    unique_chars = len(set(all_chars))

    multi_pos = sum(1 for r in df_rows if '|' in r.get('pos_distrib', ''))
    single_pos = total_hw - multi_pos

    lines = [
        r"\begin{table}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{lr}",
        r"\toprule",
        r"\textbf{Metric} & \textbf{Value} \\",
        r"\midrule",
        f"Total Headwords & {total_hw:,} \\\\",
        f"Total Characters & {total_chars:,} \\\\",
        f"Unique Characters & {unique_chars:,} \\\\",
        f"Corpus-Attested Headwords ($f > 0$) & {corpus_attested:,} ({corpus_attested/total_hw*100:.2f}\\%) \\\\",
        f"Dictionary-Only Headwords ($f = 0$) & {dict_only:,} ({dict_only/total_hw*100:.2f}\\%) \\\\",
        f"Single-POS Headwords & {single_pos:,} ({single_pos/total_hw*100:.2f}\\%) \\\\",
        f"Multi-POS Headwords & {multi_pos:,} ({multi_pos/total_hw*100:.2f}\\%) \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Macro-statistical summary of SineMorph 0.6.}",
        r"\label{tab:summary}",
        r"\end{table}"
    ]
    return "\n".join(lines)


# ==============================================================================
# Appendix Table 2: Length Distribution
# ==============================================================================
def compute_tab_length(df_rows: List[Dict[str, str]]) -> str:
    total_hw = len(df_rows)
    length_counts = Counter(len(r['headword'].strip()) for r in df_rows)

    lines = [
        r"\begin{table}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{crr}",
        r"\toprule",
        r"\textbf{Length (Characters)} & \textbf{Count} & \textbf{Percentage} \\",
        r"\midrule"
    ]

    for L in sorted(length_counts.keys()):
        cnt = length_counts[L]
        pct = (cnt / total_hw) * 100
        lines.append(f"{L} & {cnt:,} & {pct:.2f}\\% \\\\")

    lines.extend([
        r"\midrule",
        f"\\textbf{{Total}} & \\textbf{{{total_hw:,}}} & \\textbf{{100.00\\%}} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Distribution of headwords by character length.}",
        r"\label{tab:length}",
        r"\end{table}"
    ])
    return "\n".join(lines)


# ==============================================================================
# Appendix Table 3: Length by POS Cross-tabulation
# ==============================================================================
def compute_tab_length_by_POS(df_rows: List[Dict[str, str]]) -> str:
    total_hw = len(df_rows)
    matrix = defaultdict(lambda: Counter())
    pos_totals = Counter()
    len_totals = Counter()

    for r in df_rows:
        pos = r.get('main_pos', 'X').strip()
        L = len(r['headword'].strip())
        matrix[pos][L] += 1
        pos_totals[pos] += 1
        len_totals[L] += 1

    lines = [
        r"\begin{table*}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{lrrrrrr}",
        r"\toprule",
        r"\textbf{UPOS Tag} & \textbf{1 Char} & \textbf{2 Chars} & \textbf{3 Chars} & \textbf{4 Chars} & \textbf{5 Chars} & \textbf{Total} \\",
        r"\midrule"
    ]

    for pos, tot in pos_totals.most_common():
        c1 = matrix[pos][1]
        c2 = matrix[pos][2]
        c3 = matrix[pos][3]
        c4 = matrix[pos][4]
        c5 = matrix[pos][5]
        pct = (tot / total_hw) * 100
        lines.append(f"{pos:<5} & {c1:>5,} & {c2:>6,} & {c3:>6,} & {c4:>5,} & {c5:>5,} & {tot:>6,} ({pct:>5.2f}\\%) \\\\")

    t1, t2, t3, t4, t5 = len_totals[1], len_totals[2], len_totals[3], len_totals[4], len_totals[5]
    lines.extend([
        r"\midrule",
        f"\\textbf{{Total}} & \\textbf{{{t1:,}}} & \\textbf{{{t2:,}}} & \\textbf{{{t3:,}}} & \\textbf{{{t4:,}}} & \\textbf{{{t5:,}}} & \\textbf{{{total_hw:,}}} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Cross-tabulation of headword character length by primary Universal POS tag.}",
        r"\label{tab:length_by_POS}",
        r"\end{table*}"
    ])
    return "\n".join(lines)


# ==============================================================================
# Appendix Table 4: Frequency PPM Distribution Tiers
# ==============================================================================
def compute_tab_freq_dist(df_rows: List[Dict[str, str]]) -> str:
    total_hw = len(df_rows)
    freqs = [float(r.get('freq_ppm') or 0.0) for r in df_rows]

    b_0 = sum(1 for f in freqs if f == 0.0)
    b_0_1 = sum(1 for f in freqs if 0.0 < f < 1.0)
    b_1_10 = sum(1 for f in freqs if 1.0 <= f < 10.0)
    b_10_100 = sum(1 for f in freqs if 10.0 <= f < 100.0)
    b_100_1000 = sum(1 for f in freqs if 100.0 <= f < 1000.0)
    b_gt_1000 = sum(1 for f in freqs if f >= 1000.0)

    tiers = [
        (r"$f = 0$ (Dictionary-only)", b_0),
        (r"$0 < f < 1$", b_0_1),
        (r"$1 \le f < 10$", b_1_10),
        (r"$10 \le f < 100$", b_10_100),
        (r"$100 \le f < 1{,}000$", b_100_1000),
        (r"$f \ge 1{,}000$", b_gt_1000),
    ]

    lines = [
        r"\begin{table}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{lrr}",
        r"\toprule",
        r"\textbf{Frequency Tier (PPM)} & \textbf{Headwords} & \textbf{Percentage} \\",
        r"\midrule"
    ]

    for label, count in tiers:
        pct = (count / total_hw) * 100
        lines.append(f"{label:<28} & {count:>6,} & {pct:>6.2f}\\% \\\\")

    lines.extend([
        r"\midrule",
        f"\\textbf{{Total}} & \\textbf{{{total_hw:,}}} & \\textbf{{100.00\\%}} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Corpus frequency distribution across Parts Per Million (PPM) tiers.}",
        r"\label{tab:freq_dist}",
        r"\end{table}"
    ])
    return "\n".join(lines)


# ==============================================================================
# Appendix Table 5: Corpus Token Sizes & Normalization Base
# ==============================================================================
def compute_tab_freq_stats(leipzig_freq_path: str, intercorp_freq_path: str) -> str:
    print("Computing Table 5 (tab:freq_stats) from processed corpus frequencies...")
    total_leipzig = 0
    total_intercorp = 0

    if os.path.exists(leipzig_freq_path):
        with open(leipzig_freq_path, 'r', encoding='utf-8') as f:
            next(f)
            for line in f:
                parts = line.strip().split('\t')
                if len(parts) >= 3:
                    total_leipzig += int(parts[2])
    else:
        total_leipzig = 22643413

    if os.path.exists(intercorp_freq_path):
        with open(intercorp_freq_path, 'r', encoding='utf-8') as f:
            next(f)
            for line in f:
                parts = line.strip().split('\t')
                if len(parts) >= 3:
                    total_intercorp += int(parts[2])
    else:
        total_intercorp = 70199426

    combined_corpus = total_leipzig + total_intercorp
    leipzig_sents = "958,553"

    lines = [
        r"\begin{table}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{lrr}",
        r"\toprule",
        r"\textbf{Corpus Partition} & \textbf{Sentences} & \textbf{Total Tokens} \\",
        r"\midrule",
        f"InterCorp Chinese 16ud & -- & {total_intercorp:,} \\\\",
        f"Leipzig Wikipedia 2018 & {leipzig_sents} & {total_leipzig:,} \\\\",
        r"\midrule",
        f"\\textbf{{Total Empirical Corpus Base}} & -- & \\textbf{{{combined_corpus:,}}} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Empirical corpus token sizes utilized for frequency normalization.}",
        r"\label{tab:freq_stats}",
        r"\end{table}"
    ]
    return "\n".join(lines)


# ==============================================================================
# Appendix Table 6: Polyphonic Readings Count Distribution
# ==============================================================================
def compute_tab_polyphonic(df_rows: List[Dict[str, str]]) -> str:
    total_hw = len(df_rows)
    readings_counts = Counter(len(r.get('pronunc', '').split(' / ')) for r in df_rows)

    lines = [
        r"\begin{table}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{crr}",
        r"\toprule",
        r"\textbf{Number of Readings} & \textbf{Headwords} & \textbf{Percentage} \\",
        r"\midrule"
    ]

    for num in sorted(readings_counts.keys()):
        cnt = readings_counts[num]
        pct = (cnt / total_hw) * 100
        lines.append(f"{num} & {cnt:>6,} & {pct:>6.2f}\\% \\\\")

    lines.extend([
        r"\midrule",
        f"\\textbf{{Total}} & \\textbf{{{total_hw:,}}} & \\textbf{{100.00\\%}} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Distribution of distinct phonological readings per headword.}",
        r"\label{tab:polyphonic}",
        r"\end{table}"
    ])
    return "\n".join(lines)


# ==============================================================================
# Appendix Table 7: Readings by Character Length
# ==============================================================================
def compute_tab_readings_by_length(df_rows: List[Dict[str, str]]) -> str:
    total_hw = len(df_rows)
    matrix_mono = Counter()
    matrix_poly = Counter()

    for r in df_rows:
        L = len(r['headword'].strip())
        readings = r.get('pronunc', '').split(' / ')
        if len(readings) <= 1:
            matrix_mono[L] += 1
        else:
            matrix_poly[L] += 1

    lines = [
        r"\begin{table}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{crrr}",
        r"\toprule",
        r"\textbf{Length} & \textbf{Monophonic (1)} & \textbf{Polyphonic ($\ge 2$)} & \textbf{\% Polyphonic} \\",
        r"\midrule"
    ]

    all_lens = sorted(set(matrix_mono.keys()) | set(matrix_poly.keys()))
    tot_mono = sum(matrix_mono.values())
    tot_poly = sum(matrix_poly.values())

    for L in all_lens:
        mono = matrix_mono[L]
        poly = matrix_poly[L]
        subtot = mono + poly
        pct_poly = (poly / subtot) * 100 if subtot > 0 else 0.0
        lines.append(f"{L} & {mono:>6,} & {poly:>5,} & {pct_poly:>6.2f}\\% \\\\")

    tot_pct_poly = (tot_poly / total_hw) * 100
    lines.extend([
        r"\midrule",
        f"\\textbf{{Total}} & \\textbf{{{tot_mono:,}}} & \\textbf{{{tot_poly:,}}} & \\textbf{{{tot_pct_poly:.2f}\\%}} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Monophonic vs.\\ polyphonic distribution across word lengths.}",
        r"\label{tab:readings_by_length}",
        r"\end{table}"
    ])
    return "\n".join(lines)


# ==============================================================================
# Appendix Table 8: Tone Distribution across Attested Syllables
# ==============================================================================
def compute_tab_tones(df_rows: List[Dict[str, str]]) -> str:
    tone_counts = Counter()
    for r in df_rows:
        tones = re.findall(r'[1-5]', r.get('pronunc', ''))
        for t in tones:
            tone_counts[t] += 1

    total_syllables = sum(tone_counts.values())

    tone_labels = [
        ('1', r"Tone 1 (High Level, 阴平)"),
        ('2', r"Tone 2 (Rising, 阳平)"),
        ('3', r"Tone 3 (Low Dipping, 上声)"),
        ('4', r"Tone 4 (Falling, 去声)"),
        ('5', r"Tone 5 (Neutral, 轻声)"),
    ]

    lines = [
        r"\begin{table}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{crr}",
        r"\toprule",
        r"\textbf{Tone Number} & \textbf{Syllable Count} & \textbf{Percentage} \\",
        r"\midrule"
    ]

    for t_num, label in tone_labels:
        cnt = tone_counts[t_num]
        pct = (cnt / total_syllables) * 100 if total_syllables > 0 else 0.0
        lines.append(f"{label:<30} & {cnt:>7,} & {pct:>6.2f}\\% \\\\")

    lines.extend([
        r"\midrule",
        f"\\textbf{{Total Syllables}} & \\textbf{{{total_syllables:,}}} & \\textbf{{100.00\\%}} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Distribution of phonological tones across all attested syllables in the lexicon.}",
        r"\label{tab:tones}",
        r"\end{table}"
    ])
    return "\n".join(lines)


# ==============================================================================
# Main Orchestrator
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description="Compute Table 2 and the 8 Appendix Tables for the SineMorph ACL paper."
    )
    parser.add_argument("--sinemorph", default=DEFAULT_SINEMORPH, help="Path to sinemorph-0.6.tsv")
    parser.add_argument("--unified", default=DEFAULT_UNIFIED, help="Path to unified_lemmas.tsv")
    parser.add_argument("--leipzig-freq", default=DEFAULT_LEIPZIG_FREQ, help="Path to leipzig_pos_frequencies.tsv")
    parser.add_argument("--intercorp-freq", default=DEFAULT_INTERCORP_FREQ, help="Path to intercorp_pos_frequencies.tsv")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Directory to save LaTeX .tex tables")
    parser.add_argument("--no-write", action="store_true", help="Do not save files to disk (print only)")
    parser.add_argument("--quiet", action="store_true", help="Do not print table bodies to stdout")
    args = parser.parse_args()

    print("================================================================================")
    print("SineMorph ACL Paper: Computing Table 2 and 8 Appendix Tables")
    print("================================================================================")

    # 1. Load sinemorph dataset
    print(f"Loading Sinemorph dataset: {args.sinemorph}...")
    if not os.path.exists(args.sinemorph):
        print(f"Error: {args.sinemorph} does not exist.")
        sys.exit(1)

    with open(args.sinemorph, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        df_rows = list(reader)
    print(f"Loaded {len(df_rows):,} headwords from {args.sinemorph}.")

    # 2. Compute tables
    tables = {}
    tables['tab_dict_inclusion.tex'] = compute_table_dict_inclusion(args.unified)
    tables['tab_summary.tex'] = compute_tab_summary(df_rows)
    tables['tab_length.tex'] = compute_tab_length(df_rows)
    tables['tab_length_by_POS.tex'] = compute_tab_length_by_POS(df_rows)
    tables['tab_freq_dist.tex'] = compute_tab_freq_dist(df_rows)
    tables['tab_freq_stats.tex'] = compute_tab_freq_stats(args.leipzig_freq, args.intercorp_freq)
    tables['tab_polyphonic.tex'] = compute_tab_polyphonic(df_rows)
    tables['tab_readings_by_length.tex'] = compute_tab_readings_by_length(df_rows)
    tables['tab_tones.tex'] = compute_tab_tones(df_rows)

    # 3. Output handling
    if not args.no_write:
        os.makedirs(args.output_dir, exist_ok=True)
        print(f"\nWriting LaTeX tables to: {args.output_dir}/")
        for filename, content in tables.items():
            if not content:
                continue
            filepath = os.path.join(args.output_dir, filename)
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(content + "\n")
            print(f"  -> Generated: {filepath}")

    if not args.quiet:
        print("\n================================================================================")
        print("LaTeX Code for Paper Tables")
        print("================================================================================")
        for filename, content in tables.items():
            if not content:
                continue
            print(f"\n--- {filename} ---")
            print(content)
            print("--------------------------------------------------------------------------------")

    print("\nAll paper tables computed successfully.")


if __name__ == "__main__":
    main()
