#!/usr/bin/env python3

"""
Appends a numeric confidence score to each row in the unified lemmas TSV.

Scoring components:
  +2     cedict entry present
  +3     moedict entry present
  +0.5   wiktionary POS present
  +0.5 * log10(freq)  intercorp frequency contribution
  +0.5 * log10(freq)  leipzig frequency contribution
  +1     dispersion bonus (word present in both intercorp AND leipzig)

Reads from stdin, writes to stdout (header is passed through with two new
columns: "score" and "score_breakdown").
"""

import sys
import math

# Pass header through with new columns
header_line = sys.stdin.readline().rstrip("\r\n")
column_names = header_line.split("\t")
print(header_line + "\tscore\tscore_breakdown")

for line in sys.stdin:
    values = line.rstrip("\r\n").split("\t")
    row = dict(zip(column_names, values))

    score = 0.0
    breakdown = []

    if row.get("cedict_pinyin", ""):
        score += 2
        breakdown.append("cedict=2")

    if row.get("moedict_meaning_zh", ""):
        score += 3
        breakdown.append("moedict=3")

    if row.get("wiktionary_pos", ""):
        score += 0.5
        breakdown.append("wiktionary=0.5")

    if row.get("intercorp_freq", ""):
        freq_sum = sum(int(v) for v in row["intercorp_freq"].split(" | "))
        contrib = round(0.5 * math.log10(freq_sum), 4)
        score += contrib
        breakdown.append(f"intercorp={contrib}")

    if row.get("leipzig_freq", ""):
        freq_sum = sum(int(v) for v in row["leipzig_freq"].split(" | "))
        contrib = round(0.5 * math.log10(freq_sum), 4)
        score += contrib
        breakdown.append(f"leipzig={contrib}")

    if row.get("intercorp_freq", "") and row.get("leipzig_freq", ""):
        score += 1
        breakdown.append("dispersion=1")

    print(f"{line.rstrip()}\t{round(score, 4)}\t{' + '.join(breakdown)}")
