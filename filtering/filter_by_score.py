#!/usr/bin/env python3

"""
Appends a numeric confidence score to each row in the unified lemmas TSV using
the Synthetic ML Annotator models (Strategy E: Composite Rank).

Scoring components:
  score = predicted_score * log(1 + corpus_frequency)

Filters:
  - Drops rows where phrase_probability >= 0.5
  - Drops rows where combined_rank <= 0.0 (e.g. 0 occurrences in corpus)

Reads from stdin or file, writes to stdout or file.
"""

import sys
import math
import argparse
import regex
import csv

HAN_PATTERN = regex.compile(r'^\p{Han}+$')

def main():
    parser = argparse.ArgumentParser(description="Append a numeric confidence score using Synthetic ML predictions.")
    parser.add_argument("--input", help="Input file (defaults to stdin)")
    parser.add_argument("--output", help="Output file (defaults to stdout)")
    parser.add_argument("--ml-scores", default="filtering/ml_scoring/synthetic_ml_scored_lemmas.tsv", help="Path to ML scored TSV")
    parser.add_argument("--min-score", type=float, default=0.0, help="Minimum combined rank to keep")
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
        # Load ML scores into a dict keyed by simplified
        ml_scores = {}
        with open(args.ml_scores, "r", encoding="utf-8") as f_ml:
            ml_reader = csv.DictReader(f_ml, delimiter="\t", quoting=csv.QUOTE_NONE)
            for row in ml_reader:
                ml_scores[row['simplified']] = {
                    'predicted_score': float(row.get('predicted_score', 0)),
                    'phrase_probability': float(row.get('phrase_probability', 1.0))
                }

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

            simp_word = row.get("simplified", "")
            if not simp_word or len(simp_word) > 5 or not HAN_PATTERN.match(simp_word):
                continue

            cedict_meaning = row.get("cedict_meaning_en", "").strip()
            if cedict_meaning.lower().startswith("(bound form)"):
                continue

            # Calculate total freq for Strategy E
            intercorp_freq = row.get("intercorp_freq", "")
            leipzig_freq = row.get("leipzig_freq", "")
            freq_sum = 0
            if intercorp_freq:
                freq_sum += sum(int(v) for v in intercorp_freq.split(" | "))
            if leipzig_freq:
                freq_sum += sum(int(v) for v in leipzig_freq.split(" | "))

            if simp_word in ml_scores:
                ml_data = ml_scores[simp_word]
                predicted_score = ml_data['predicted_score']
                phrase_probability = ml_data['phrase_probability']
                
                # Strategy E filtering: must not be a phrase
                if phrase_probability >= 0.5:
                    continue
                
                # Strategy E combined rank
                combined_rank = predicted_score * math.log1p(freq_sum)
                
                if combined_rank > args.min_score:
                    breakdown = f"ML_score={predicted_score:.2f} * log(1+freq)={math.log1p(freq_sum):.2f}"
                    f_out.write(f"{line_stripped}\t{round(combined_rank, 4)}\t{breakdown}\n")
    finally:
        if args.input and args.input != sys.stdin.name:
            f_in.close()
        if args.output and args.output != sys.stdout.name:
            f_out.close()

if __name__ == "__main__":
    main()
