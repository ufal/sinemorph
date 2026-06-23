#!/usr/bin/env python3

"""
Filters POS tags and recalculates frequencies based on treebank POS constraints.
"""

import sys
import csv
import re
import argparse
from collections import defaultdict
from opencc import OpenCC

# Mapping from CTB tags to standard UPOS to ensure compatibility with Trankit/UDPipe
CTB_TO_UPOS = {
    'NN': ['NOUN'],
    'NR': ['PROPN', 'NOUN'],
    'NT': ['NOUN'],
    'VV': ['VERB'],
    'VC': ['VERB'],
    'VE': ['VERB'],
    'AD': ['ADV'],
    'P': ['ADP'],
    'JJ': ['ADJ'],
    'CD': ['NUM'],
    'OD': ['NUM'],
    'M': ['NOUN', 'NUM', 'PART'],
    'CC': ['CCONJ'],
    'CS': ['SCONJ'],
    'DEC': ['PART'],
    'DEG': ['PART'],
    'DEV': ['PART'],
    'DER': ['PART'],
    'AS': ['PART'],
    'SP': ['PART'],
    'ETC': ['PART'],
    'MSP': ['PART'],
    'PN': ['PRON'],
    'PU': ['PUNCT'],
    'IJ': ['INTJ'],
    'ON': ['X'],
    'LB': ['ADP'],
    'SB': ['ADP'],
    'BA': ['ADP'],
    'VA': ['ADJ', 'VERB'],
}

def get_allowed_upos(pos_set):
    allowed = set(pos_set)
    for p in pos_set:
        if p in CTB_TO_UPOS:
            for upos in CTB_TO_UPOS[p]:
                allowed.add(upos)
    # Ensure lowercase/uppercase compatibility just in case
    return set(x.upper() for x in allowed)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--treebank", required=True)
    parser.add_argument("--leipzig-freqs", required=True)
    parser.add_argument("--intercorp-freqs", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    maxInt = sys.maxsize
    while True:
        try:
            csv.field_size_limit(maxInt)
            break
        except OverflowError:
            maxInt = int(maxInt / 10)

    s2t = OpenCC('s2t')

    # 1. Load treebank valid POS
    treebank_valid = defaultdict(set)
    with open(args.treebank, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            word = row.get("word", "")
            pos = row.get("pos", "")
            if word and pos:
                treebank_valid[word].add(pos)

    # Convert to allowed UPOS sets
    for word in treebank_valid:
        treebank_valid[word] = get_allowed_upos(treebank_valid[word])

    # 2. Filter input TSV
    print("Filtering input TSV...", file=sys.stderr)
    with open(args.input, "r", encoding="utf-8") as fin, open(args.output, "w", encoding="utf-8", newline="") as fout:
        reader = csv.DictReader(fin, delimiter="\t", quoting=csv.QUOTE_NONE)
        fieldnames = reader.fieldnames
        
        writer = csv.DictWriter(fout, fieldnames=fieldnames, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, escapechar='\\')
        writer.writeheader()

        for row in reader:
            trad = row.get("traditional", "")
            valid_pos_set = treebank_valid.get(trad, None)

            def filter_corpus_pos(pos_str):
                if not pos_str:
                    return pos_str, ""
                pos_list = [p.strip().upper() for p in pos_str.split("|") if p.strip()]
                
                # 1. Treebank filtering (only if the word exists in the treebank)
                if valid_pos_set is not None:
                    kept_by_treebank = []
                    for p in pos_list:
                        parts = p.split(":")
                        if parts[0].strip() in valid_pos_set:
                            kept_by_treebank.append(p)
                    pos_list = kept_by_treebank

                # 2. Parse remaining tags and calculate total frequency
                total_freq = 0
                parsed_tags = []
                for p in pos_list:
                    parts = p.split(":")
                    if len(parts) >= 2 and parts[1].strip().isdigit():
                        count = int(parts[1].strip())
                        total_freq += count
                        parsed_tags.append((parts[0].strip(), count, p))
                
                # 3. 10% filter (drop any tag occurring less than 10% of the total frequency)
                final_kept = []
                new_freq = 0
                threshold = total_freq * 0.10
                for tag, count, orig_str in parsed_tags:
                    if count >= threshold:
                        final_kept.append(orig_str)
                        new_freq += count
                
                new_pos_str = " | ".join(sorted(final_kept))
                new_freq_str = str(new_freq) if new_freq > 0 else ""
                return new_pos_str, new_freq_str

            for corpus in ["leipzig", "intercorp"]:
                pos_col = f"{corpus}_pos"
                freq_col = f"{corpus}_freq"
                orig_pos_str = row.get(pos_col, "")
                
                if orig_pos_str:
                    new_pos_str, new_freq_str = filter_corpus_pos(orig_pos_str)
                    if new_pos_str != orig_pos_str:
                        row[pos_col] = new_pos_str
                        row[freq_col] = new_freq_str

            writer.writerow(row)

if __name__ == "__main__":
    main()
