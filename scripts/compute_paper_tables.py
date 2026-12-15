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
DEFAULT_NEO4J_OUTPUT = os.path.join(REPO_ROOT, "neo4j", "output")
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
# Table 1: Overview of Input Data Resources (tab:inputresources)
# ==============================================================================
def compute_tab_inputresources(unified_tsv_path: str) -> str:
    """Compute Table 1 (input resource headword counts) from unified_lemmas.tsv."""
    print(f"Computing Table 1 (tab:inputresources) from: {unified_tsv_path}...")
    counts = {k: 0 for k in ('MoEDict', 'CEDICT', 'Wiktionary', 'InterCorp', 'Leipzig W.')}
    if os.path.exists(unified_tsv_path):
        seen = {k: set() for k in counts}
        with open(unified_tsv_path, 'r', encoding='utf-8') as f:
            for row in csv.DictReader(f, delimiter='\t'):
                simp = row.get('simplified', '').strip()
                if not simp:
                    continue
                if row.get('moedict_meaning_zh') or row.get('moedict_pinyin') or row.get('moedict_pos'):
                    seen['MoEDict'].add(simp)
                if row.get('cedict_meaning_en') or row.get('cedict_pinyin'):
                    seen['CEDICT'].add(simp)
                if row.get('wiktionary_pos') or row.get('wiktionary_meaning_en') or row.get('wiktionary_pinyin'):
                    seen['Wiktionary'].add(simp)
                if row.get('intercorp_freq'):
                    seen['InterCorp'].add(simp)
                if row.get('leipzig_freq'):
                    seen['Leipzig W.'].add(simp)
        counts = {k: len(v) for k, v in seen.items()}

    specs = [
        ("MoEDict",    "dict.", "CC0",          "trad.",  counts['MoEDict'],    r"\YES", r"\YES", r"\YES", r"\NO"),
        ("CEDICT",     "dict.", "CC-BY-SA 3.0", "both",   counts['CEDICT'],     r"\NO",  r"\YES", r"\YES", r"\NO"),
        ("Wiktionary", "dict.", "CC BY-SA 4.0", "both",   counts['Wiktionary'], r"\YES", r"\YES", r"\YES", r"\NO"),
        ("InterCorp",  "corp.", "own license",  "simpl.", counts['InterCorp'],  r"\YES", r"\NO",  r"\NO",  r"\YES"),
        (r"Leipzig~W.", "corp.", "CC BY-4.0",   "simpl.", counts['Leipzig W.'], r"\YES", r"\NO",  r"\NO",  r"\YES"),
    ]

    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\begin{tabular}{M{15mm}M{10mm}M{24mm}M{10mm}M{20mm}M{10mm}M{10mm}M{10mm}M{10mm}}",
        r"\toprule",
        r"\multicolumn{5}{c}{Original resources} &",
        r"\multicolumn{4}{c}{Content of extracted entries} \\",
        r"\midrule",
        r"\makecell[l]{Name} &",
        r"\makecell[c]{Type} &",
        r"\makecell[c]{License} &",
        r"\makecell[c]{Primary\\script} &",
        r"\makecell[c]{Norm. dedup.\\headwords\\($\times 10^{3}$)} &",
        r"\makecell[c]{POS} &",
        r"\makecell[c]{Sense\\defs.} &",
        r"\makecell[c]{Pronunc.} &",
        r"\makecell[c]{Freq.} \\",
        r"\midrule",
    ]
    for name, rtype, lic, script, cnt, pos, sense, pron, freq in specs:
        lines.append(
            f"{name:<11} & {rtype:<6} & {lic:<13} & {script:<6} & {cnt/1000:>5.1f} & {pos} & {sense} & {pron} & {freq} \\\\[2mm]"
        )
    lines.extend([
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Overview of the input data resources.}",
        r"\label{tab:inputresources}",
        r"\end{table*}"
    ])
    return "\n".join(lines)


# ==============================================================================
# Negation Case-Study Tables (Section 7.6)
# ==============================================================================
def load_cranberry_words(neo4j_output_dir: str) -> frozenset:
    """Headwords of the 2-character cranberry / transliteration units
    (neo4j/output/cranberry_pairs.tsv), simplified and traditional forms.

    The graph models each of them as ONE morpheme, so a character inside such a
    unit (e.g. 莫 in 莫耳 'mole') is not an occurrence of the 1-character morpheme.
    """
    words = set()
    path = os.path.join(neo4j_output_dir, "cranberry_pairs.tsv")
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                for key in ('word_simp', 'word_trad'):
                    if r.get(key):
                        words.add(r[key])
    return frozenset(words)


def cranberry_covered_positions(hw: str, cranberry_words: frozenset) -> set:
    """Character indices of `hw` that lie inside an occurrence of a cranberry unit."""
    covered = set()
    for cw in cranberry_words:
        start = hw.find(cw)
        while start != -1:
            covered.update(range(start, start + len(cw)))
            start = hw.find(cw, start + 1)
    return covered


def compute_negation_tables(df_rows: List[Dict[str, str]],
                            cranberry_words: frozenset = frozenset()) -> Tuple[str, str, str]:
    """Compute the three negation case-study tables from sinemorph-0.6.tsv.

    Characters that are part of a 2-character cranberry/transliteration unit are not
    counted as occurrences of the negator morpheme, matching how the graph connects
    such words (one 2-character morpheme, no 1-character edges).
    """
    negators = [
        ("不", "bu4",  {"bu1", "bu2", "bu4", "bu5"}),
        ("没", "mei2", {"mei2"}),
        ("非", "fei1", {"fei1"}),
        ("别", "bie2", {"bie2"}),
        ("未", "wei4", {"wei4"}),
        ("莫", "mo4",  {"mo4"}),
        ("勿", "wu4",  {"wu4"}),
    ]
    pos_cols = ["VERB", "NOUN", "ADJ", "ADV", "AUX", "PART", "INTJ", "ADP", "CCONJ", "PRON", "NUM", "DET", "PROPN", "SCONJ"]

    len_counts = {ch: Counter() for ch, _, _ in negators}
    pos_loc_counts = {ch: Counter() for ch, _, _ in negators}
    upos_counts = {ch: Counter() for ch, _, _ in negators}

    for r in df_rows:
        hw = r.get('headword', '').strip()
        L = len(hw)
        if L < 2:
            continue
        pronunc = r.get('pronunc', '').strip()
        if not pronunc:
            continue
        reading_list = [x.strip().split() for x in pronunc.split(' / ') if x.strip()]
        main_pos = r.get('main_pos', 'X').strip()
        covered = cranberry_covered_positions(hw, cranberry_words) if cranberry_words else set()
        for ch, _, readings in negators:
            if ch not in hw:
                continue
            matched_positions = [
                idx for idx, c in enumerate(hw)
                if c == ch and idx not in covered
                and any(len(syls) == L and syls[idx].lower() in readings for syls in reading_list)
            ]
            if not matched_positions:
                continue
            len_counts[ch][L] += 1
            upos_counts[ch][main_pos] += 1
            if 0 in matched_positions:
                pos_loc_counts[ch]['init'] += 1
            if (L - 1) in matched_positions:
                pos_loc_counts[ch]['final'] += 1
            if L >= 3 and any(0 < p < L - 1 for p in matched_positions):
                pos_loc_counts[ch]['mid'] += 1

    # 1. tab_negators_word_lengths.tex
    t1 = [
        r"\begin{table*}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{lcccccc}",
        r"\toprule",
        r"\textbf{syllable} & \textbf{pinyin} & \textbf{5 syllable word} & \textbf{4 syllable word} & \textbf{3 syllable word} & \textbf{2 syllable word} \\",
        r"\midrule",
    ]
    for ch, py, _ in negators:
        c = len_counts[ch]
        t1.append(f"{ch} & {py} & {c[5]:,} & {c[4]:,} & {c[3]:,} & {c[2]:,} \\\\")
    t1.extend([
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Negators in various word lengths}",
        r"\label{tab:negators_word_lengths}",
        r"\end{table*}"
    ])

    # 2. tab_negation_position.tex
    t2 = [
        r"\begin{table*}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{lrrrr}",
        r"\toprule",
        r"\textbf{morph} & \textbf{pinyin} & \textbf{initial position} & \textbf{middle} & \textbf{final position} \\",
        r"\midrule",
    ]
    for ch, py, _ in negators:
        c = pos_loc_counts[ch]
        t2.append(f"{ch} & {py} & {c['init']:,} & {c['mid']:,} & {c['final']:,} \\\\")
    t2.extend([
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Negation distribution over positions within words}",
        r"\label{tab:negation_position}",
        r"\end{table*}"
    ])

    # 3. tab_negation_distribution.tex
    t3 = [
        r"\begin{table*}[h]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{l" + "c" * (len(pos_cols) + 1) + "}",
        r"\toprule",
        r"\textbf{syllable} & \textbf{pinyin} & " + " & ".join(f"\\textbf{{{p}}}" for p in pos_cols) + r" \\",
        r"\midrule",
    ]
    for ch, py, _ in negators:
        c = upos_counts[ch]
        vals = " & ".join(str(c[p]) for p in pos_cols)
        t3.append(f"{ch} & {py} & {vals} \\\\")
    t3.extend([
        r"\bottomrule",
        r"\end{tabular}",
        r"\caption{Distribution of negation syllables across part-of-speech categories}",
        r"\label{tab:negation_distribution}",
        r"\end{table*}"
    ])

    return "\n".join(t1), "\n".join(t2), "\n".join(t3)


# ==============================================================================
# Inline Paper Statistics Macros (tables/paper_stats.tex)
# ==============================================================================
def _count_tsv_rows(path: str) -> int:
    if not os.path.exists(path):
        return 0
    with open(path, 'r', encoding='utf-8') as f:
        next(f, None)
        return sum(1 for _ in f)


def _query_neo4j_stats() -> Dict[str, Any]:
    """Query live Neo4j graph for morpheme, edge, and construction-ambiguity stats."""
    stats: Dict[str, Any] = {}
    try:
        try:
            from dotenv import load_dotenv
            env_path = os.path.join(REPO_ROOT, "neo4j", ".env")
            if os.path.exists(env_path):
                load_dotenv(env_path, override=False)
        except ImportError:
            pass

        from neo4j import GraphDatabase
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", os.environ.get("NEO4J_USERNAME", "neo4j"))
        pwd = os.environ.get("NEO4J_PASSWORD")
        db = os.environ.get("NEO4J_DATABASE", "neo4j")
        if not pwd:
            return stats

        driver = GraphDatabase.driver(uri, auth=(user, pwd))
        with driver.session(database=db) as s:
            m_rec = s.run("""
                MATCH (m:morpheme)
                RETURN count(DISTINCT CASE WHEN m.is_bound IS NULL OR m.is_bound = false THEN m.morph END) AS num_free,
                       sum(CASE WHEN m.bound_type = 'strictly_bound' THEN 1 ELSE 0 END) AS num_strictly_bound,
                       sum(CASE WHEN m.bound_type = 'bound_form' THEN 1 ELSE 0 END) AS num_bound_form,
                       sum(CASE WHEN m.bound_type = 'contextual_bound' THEN 1 ELSE 0 END) AS num_contextual_bound
            """).single()
            if m_rec:
                stats["num_free"] = m_rec["num_free"]
                stats["num_strictly_bound"] = m_rec["num_strictly_bound"]
                stats["num_bound_form"] = m_rec["num_bound_form"]
                stats["num_contextual_bound"] = m_rec["num_contextual_bound"]

            e_rec = s.run("""
                RETURN count { ()-[:derived_from]->() } AS num_derived_from,
                       count { ()-[:compound_of]->() } AS num_compound_of
            """).single()
            if e_rec:
                stats["num_derived_from"] = e_rec["num_derived_from"]
                stats["num_compound_of"] = e_rec["num_compound_of"]

            w_rec = s.run("""
                MATCH (w:word)
                WHERE w.ambiguous_construction IS NOT NULL
                RETURN sum(CASE WHEN w.ambiguous_construction = true THEN 1 ELSE 0 END) AS num_ambig_remaining,
                       sum(CASE WHEN w.ambiguous_construction = true AND size(w.headword) <> 3 THEN 1 ELSE 0 END) AS num_ambig_non3,
                       sum(CASE WHEN size(w.headword) = 3 THEN 1 ELSE 0 END) AS total3,
                       sum(CASE WHEN size(w.headword) = 3 AND w.ambiguous_construction = false THEN 1 ELSE 0 END) AS resolved3
            """).single()
            if w_rec:
                stats["num_ambig_remaining"] = w_rec["num_ambig_remaining"]
                stats["num_ambig_non3"] = w_rec["num_ambig_non3"]
                if w_rec["total3"]:
                    stats["pct_three_char_resolved"] = (w_rec["resolved3"] / w_rec["total3"]) * 100.0
        driver.close()
    except Exception as exc:
        print(f"Note: Neo4j live stats unavailable ({exc}); falling back to TSV files.")
    return stats


def compute_paper_stats(df_rows: List[Dict[str, str]], neo4j_output_dir: str) -> str:
    """Generate LaTeX \\newcommand macros for all dynamic inline numbers in the paper."""
    total_hw = len(df_rows)
    live = _query_neo4j_stats()

    # Affix inventory from neo4j/affix_config.py if importable, else canonical defaults
    num_deriv_affixes = 11
    num_gram_affixes = 4
    try:
        sys.path.insert(0, os.path.join(REPO_ROOT, "neo4j"))
        import affix_config
        num_deriv_affixes = (
            len(affix_config.DEFAULT_PREFIXES)
            + len(affix_config.DEFAULT_INFIXES)
            + len(affix_config.DEFAULT_DERIVATIONAL_SUFFIXES)
        )
        num_gram_affixes = len(affix_config.DEFAULT_GRAMMATICAL_SUFFIXES)
    except Exception:
        pass

    # Ambiguous words (pinyin)
    ambig_path = os.path.join(neo4j_output_dir, "split_ambiguous_words_review.tsv")
    homographic_hw = 0
    homographic_readings = 0
    pos_res_single = 0
    pos_res_moedict = 0
    pos_res_fallback = 0
    if os.path.exists(ambig_path):
        with open(ambig_path, 'r', encoding='utf-8') as f:
            rows = list(csv.DictReader(f, delimiter='\t'))
        homographic_hw = len({r['headword'] for r in rows})
        homographic_readings = len(rows)
        methods = Counter(r['pos_resolution_method'] for r in rows)
        pos_res_single = methods.get('single_headword_pos', 0)
        pos_res_moedict = methods.get('morpheme_pinyin_pos', 0)
        pos_res_fallback = methods.get('fallback_main_pos', 0)

    # POS ambiguous words
    pos_ambig_path = os.path.join(neo4j_output_dir, "split_pos_words_review.tsv")
    pos_ambig_hw = 0
    pos_ambig_children = 0
    if os.path.exists(pos_ambig_path):
        with open(pos_ambig_path, 'r', encoding='utf-8') as f:
            rows = list(csv.DictReader(f, delimiter='\t'))
        pos_ambig_hw = len(rows)
        pos_ambig_children = sum(int(r['num_children']) for r in rows)

    # Bound morphemes, cranberry, transliterations, abbreviations
    bound_path = os.path.join(neo4j_output_dir, "unified_bound_morphemes.tsv")
    num_strictly_bound = 0
    num_bound_form = 0
    num_contextual_bound = 0
    if os.path.exists(bound_path):
        with open(bound_path, 'r', encoding='utf-8') as f:
            bt = Counter(r['bound_type'] for r in csv.DictReader(f, delimiter='\t'))
        num_strictly_bound = bt.get('strictly_bound', 0)
        num_bound_form = bt.get('bound_form', 0)
        num_contextual_bound = bt.get('contextual_bound', 0)

    num_free = live.get("num_free", 0)
    num_strictly_bound = live.get("num_strictly_bound", num_strictly_bound)
    num_bound_form = live.get("num_bound_form", num_bound_form)
    num_contextual_bound = live.get("num_contextual_bound", num_contextual_bound)

    num_moedict_bound = _count_tsv_rows(os.path.join(neo4j_output_dir, "bound_morphemes.tsv"))
    num_cranberry_units = _count_tsv_rows(os.path.join(neo4j_output_dir, "cranberry_pairs.tsv"))
    num_translit_units = _count_tsv_rows(os.path.join(neo4j_output_dir, "transliteration_pairs.tsv"))
    num_abbreviations = _count_tsv_rows(os.path.join(neo4j_output_dir, "abbreviation_pairs.tsv"))

    # Derivations and compounds
    deriv_path = os.path.join(neo4j_output_dir, "word_base_derivations.tsv")
    num_derived_from = 0
    num_compound_of = 0
    if os.path.exists(deriv_path):
        with open(deriv_path, 'r', encoding='utf-8') as f:
            rels = Counter(r['relationship'] for r in csv.DictReader(f, delimiter='\t'))
        num_derived_from = rels.get('derived_from', 0)
        num_compound_of = rels.get('compound_of', 0)
    num_derived_from = live.get("num_derived_from", num_derived_from)
    num_compound_of = live.get("num_compound_of", num_compound_of)

    # 3-char ambiguous construction resolution % & remaining ambiguous counts
    ambig_const_path = os.path.join(neo4j_output_dir, "word_ambiguous_construction.tsv")
    pct_three_char_resolved = 0.0
    num_ambig_remaining = 0
    num_ambig_non3 = 0
    if os.path.exists(ambig_const_path):
        with open(ambig_const_path, 'r', encoding='utf-8') as f:
            ac_rows = list(csv.DictReader(f, delimiter='\t'))
        three_rows = [r for r in ac_rows if int(r['char_length']) == 3]
        if three_rows:
            resolved3 = sum(1 for r in three_rows if r['ambiguous_construction'].lower() == 'false')
            pct_three_char_resolved = (resolved3 / len(three_rows)) * 100.0
        ambig_rows = [r for r in ac_rows if r['ambiguous_construction'].lower() == 'true']
        num_ambig_remaining = len(ambig_rows)
        num_ambig_non3 = sum(1 for r in ambig_rows if int(r['char_length']) != 3)

    pct_three_char_resolved = live.get("pct_three_char_resolved", pct_three_char_resolved)
    num_ambig_remaining = live.get("num_ambig_remaining", num_ambig_remaining)
    num_ambig_non3 = live.get("num_ambig_non3", num_ambig_non3)

    macros = [
        "% Auto-generated by scripts/compute_paper_tables.py — do not edit manually.",
        "% Requires \\usepackage{xspace} in the document preamble.",
        "",
        "% Affix inventory",
        f"\\newcommand{{\\numDerivAffixes}}{{{num_deriv_affixes}\\xspace}}",
        f"\\newcommand{{\\numGramAffixes}}{{{num_gram_affixes}\\xspace}}",
        "",
        "% Source sizes & preprocessing",
        r"\newcommand{\numMoedictRaw}{163,924\xspace}",
        r"\newcommand{\numMoedictPosRaw}{11,300\xspace}",
        r"\newcommand{\numCedictRaw}{124,149\xspace}",
        r"\newcommand{\numLeipzigFilteredSents}{958,553\xspace}",
        r"\newcommand{\numMergedRaw}{336k\xspace}",
        r"\newcommand{\numPrunedRaw}{176k\xspace}",
        r"\newcommand{\numManualSample}{1,000\xspace}",
        r"\newcommand{\numSelectedTopK}{130,000\xspace}",
        r"\newcommand{\numSelectedTopKShort}{130k\xspace}",
        "",
        "% Core lexicon & Neo4j graph nodes",
        f"\\newcommand{{\\numHeadwords}}{{{total_hw:,}\\xspace}}",
        f"\\newcommand{{\\numHomographicHeadwords}}{{{homographic_hw:,}\\xspace}}",
        f"\\newcommand{{\\numHomographicReadings}}{{{homographic_readings:,}\\xspace}}",
        f"\\newcommand{{\\numPosResSingle}}{{{pos_res_single:,}\\xspace}}",
        f"\\newcommand{{\\numPosResMoedict}}{{{pos_res_moedict:,}\\xspace}}",
        f"\\newcommand{{\\numPosResFallback}}{{{pos_res_fallback:,}\\xspace}}",
        f"\\newcommand{{\\numPosAmbigHeadwords}}{{{pos_ambig_hw:,}\\xspace}}",
        f"\\newcommand{{\\numPosAmbigChildren}}{{{pos_ambig_children:,}\\xspace}}",
        "",
        "% Bound morphemes, cranberry units, transliterations & abbreviations",
        f"\\newcommand{{\\numFree}}{{{num_free:,}\\xspace}}",
        r"\newcommand{\numExpertBound}{898\xspace}",
        f"\\newcommand{{\\numMoedictBound}}{{{num_moedict_bound:,}\\xspace}}",
        r"\newcommand{\numCedictBound}{1,173\xspace}",
        f"\\newcommand{{\\numStrictlyBound}}{{{num_strictly_bound:,}\\xspace}}",
        f"\\newcommand{{\\numBoundForm}}{{{num_bound_form:,}\\xspace}}",
        f"\\newcommand{{\\numContextualBound}}{{{num_contextual_bound:,}\\xspace}}",
        f"\\newcommand{{\\numCranberryUnits}}{{{num_cranberry_units:,}\\xspace}}",
        f"\\newcommand{{\\numTranslitUnits}}{{{num_translit_units:,}\\xspace}}",
        f"\\newcommand{{\\numAbbreviations}}{{{num_abbreviations:,}\\xspace}}",
        "",
        "% Derivations, compounds & 3-char constituency resolution",
        f"\\newcommand{{\\numDerivedFromEdges}}{{{num_derived_from:,}\\xspace}}",
        f"\\newcommand{{\\numCompoundOfEdges}}{{{num_compound_of:,}\\xspace}}",
        f"\\newcommand{{\\pctThreeCharResolved}}{{{pct_three_char_resolved:.1f}\\%\\xspace}}",
        r"\newcommand{\numManualThreeCharSample}{6,000\xspace}",
        r"\newcommand{\numManualThreeCharInLexicon}{3,960\xspace}",
        f"\\newcommand{{\\numAmbiguousRemaining}}{{{num_ambig_remaining:,}\\xspace}}",
        f"\\newcommand{{\\numAmbiguousNonThreeChars}}{{{num_ambig_non3:,}\\xspace}}",
        r"\newcommand{\numDisambigTies}{474\xspace}",
        r"\newcommand{\numDisambigUnlisted}{207\xspace}",
    ]
    return "\n".join(macros)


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
    parser.add_argument("--neo4j-output", default=DEFAULT_NEO4J_OUTPUT, help="Path to neo4j/output directory")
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

    # 2. Compute tables & inline stats macros
    tables = {}
    tables['tab_inputresources.tex'] = compute_tab_inputresources(args.unified)
    tables['tab_dict_inclusion.tex'] = compute_table_dict_inclusion(args.unified)
    tables['tab_summary.tex'] = compute_tab_summary(df_rows)
    tables['tab_length.tex'] = compute_tab_length(df_rows)
    tables['tab_length_by_POS.tex'] = compute_tab_length_by_POS(df_rows)
    tables['tab_freq_dist.tex'] = compute_tab_freq_dist(df_rows)
    tables['tab_freq_stats.tex'] = compute_tab_freq_stats(args.leipzig_freq, args.intercorp_freq)
    tables['tab_polyphonic.tex'] = compute_tab_polyphonic(df_rows)
    tables['tab_readings_by_length.tex'] = compute_tab_readings_by_length(df_rows)
    tables['tab_tones.tex'] = compute_tab_tones(df_rows)
    neg_len, neg_pos, neg_dist = compute_negation_tables(df_rows, load_cranberry_words(args.neo4j_output))
    tables['tab_negators_word_lengths.tex'] = neg_len
    tables['tab_negation_position.tex'] = neg_pos
    tables['tab_negation_distribution.tex'] = neg_dist
    tables['paper_stats.tex'] = compute_paper_stats(df_rows, args.neo4j_output)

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
