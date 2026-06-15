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
import argparse
import regex

HAN_PATTERN = regex.compile(r'^\p{Han}+$')

def main():
    parser = argparse.ArgumentParser(description="Append a numeric confidence score to each row in the unified lemmas TSV.")
    parser.add_argument("--input", help="Input file (defaults to stdin)")
    parser.add_argument("--output", help="Output file (defaults to stdout)")
    args = parser.parse_args()

    if args.input:
        f_in = open(args.input, "r", encoding="utf-8")
    else:
        f_in = sys.stdin

    if args.output:
        f_out = open(args.output, "w", encoding="utf-8", newline="\n")
    else:
        f_out = sys.stdout

    try:
        # Pass header through with new columns
        header_line = f_in.readline()
        if not header_line:
            return
        header_line = header_line.rstrip("\r\n")
        column_names = header_line.split("\t")
        f_out.write(header_line + "\tscore\tscore_breakdown\n")

        for line in f_in:
            line_stripped = line.rstrip("\r\n")
            if not line_stripped:
                continue
            values = line_stripped.split("\t")
            row = dict(zip(column_names, values))

            trad_word = row.get("traditional", "")
            if not trad_word or len(trad_word) > 5 or not HAN_PATTERN.match(trad_word):
                continue

            cedict_meaning = row.get("cedict_meaning_en", "").strip()
            if cedict_meaning.lower().startswith("(bound form)"):
                continue

            score = 0.0
            breakdown = []

            if row.get("cedict_pinyin", ""):
                score += 3
                breakdown.append("cedict=3")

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

            if score > 3.0:
                f_out.write(f"{line_stripped}\t{round(score, 4)}\t{' + '.join(breakdown)}\n")
    finally:
        if args.input:
            f_in.close()
        if args.output:
            f_out.close()

if __name__ == "__main__":
    main()
