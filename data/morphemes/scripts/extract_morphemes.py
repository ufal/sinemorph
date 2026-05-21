#!/usr/bin/env python3
"""
Extracts 2-character words from the unified dataset where both constituent characters
exist as individual 1-character words with score > 2.
"""

import argparse
import csv
import os
import sys

def main():
    parser = argparse.ArgumentParser(description="Extract 2-character words where both constituent characters exist as 1-character words with score > 2.")
    parser.add_argument("--input", required=True, help="Input final_lemmas_with_signature.tsv file")
    parser.add_argument("--output-txt", help="Output text file for plain list of words")
    parser.add_argument("--output-tsv", help="Output TSV file for detailed rows")
    parser.add_argument("--min-score", type=float, default=3.0, help="Minimum score threshold (exclusive)")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: Input file {args.input} does not exist.")
        sys.exit(1)

    # We will load all rows
    words_1char = {} # word -> row dict
    words_2char = [] # list of row dicts

    print(f"Loading words from {args.input}...")
    with open(args.input, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        fieldnames = reader.fieldnames
        for row in reader:
            word = row.get("traditional", "").strip()
            if not word:
                continue
            
            score_str = row.get("score", "0")
            try:
                score = float(score_str)
            except ValueError:
                score = 0.0

            if score <= args.min_score:
                continue

            if len(word) == 1:
                words_1char[word] = row
            elif len(word) == 2:
                words_2char.append(row)

    print(f"Found {len(words_1char)} 1-character words and {len(words_2char)} 2-character words with score > {args.min_score}.")

    # Now filter the 2-character words
    matching_words = []
    
    for row in words_2char:
        word = row["traditional"]
        char1 = word[0]
        char2 = word[1]
        
        if char1 in words_1char and char2 in words_1char:
            # Create a copy and add char1, char2 details
            new_row = row.copy()
            new_row["char1"] = char1
            new_row["char2"] = char2
            matching_words.append(new_row)

    print(f"Found {len(matching_words)} 2-character words where both characters exist as separate words.")

    # Write output TXT
    if args.output_txt:
        if os.path.dirname(args.output_txt):
            os.makedirs(os.path.dirname(args.output_txt), exist_ok=True)
        with open(args.output_txt, "w", encoding="utf-8", newline="\n") as f:
            for row in matching_words:
                f.write(row["traditional"] + "\n")
        print(f"Saved list to {args.output_txt}")

    # Write output TSV
    if args.output_tsv:
        if os.path.dirname(args.output_tsv):
            os.makedirs(os.path.dirname(args.output_tsv), exist_ok=True)
        
        out_fieldnames = ["char1", "char2"] + fieldnames
        
        with open(args.output_tsv, "w", encoding="utf-8", newline="\n") as f:
            writer = csv.DictWriter(f, fieldnames=out_fieldnames, delimiter="\t")
            writer.writeheader()
            for row in matching_words:
                writer.writerow(row)
        print(f"Saved detailed TSV to {args.output_tsv}")

if __name__ == "__main__":
    main()
