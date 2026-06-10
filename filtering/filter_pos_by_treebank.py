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

    # 2. Load leipzig freqs
    print("Loading Leipzig frequencies...", file=sys.stderr)
    leipzig_freqs = defaultdict(lambda: defaultdict(int))
    with open(args.leipzig_freqs, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        for row in reader:
            simp = (row.get("word") or "").strip()
            pos = (row.get("pos") or "").strip().upper()
            freq = (row.get("count") or "").strip()
            if not re.match(r"^[\u4e00-\u9fff]+$", simp):
                continue
            if not freq.isdigit() or int(freq) < 10:
                continue
            trad = s2t.convert(simp)
            leipzig_freqs[trad][pos] += int(freq)

    # 3. Load intercorp freqs
    print("Loading Intercorp frequencies...", file=sys.stderr)
    intercorp_freqs = defaultdict(lambda: defaultdict(int))
    with open(args.intercorp_freqs, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        for row in reader:
            simp = (row.get("word") or "").strip()
            pos = (row.get("pos") or "").strip().upper()
            freq = (row.get("count") or "").strip()
            if not re.match(r"^[\u4e00-\u9fff]+$", simp):
                continue
            if not freq.isdigit() or int(freq) < 10:
                continue
            trad = s2t.convert(simp)
            intercorp_freqs[trad][pos] += int(freq)

    # 4. Filter input TSV
    print("Filtering input TSV...", file=sys.stderr)
    with open(args.input, "r", encoding="utf-8") as fin, open(args.output, "w", encoding="utf-8", newline="") as fout:
        reader = csv.DictReader(fin, delimiter="\t", quoting=csv.QUOTE_NONE)
        fieldnames = reader.fieldnames
        
        writer = csv.DictWriter(fout, fieldnames=fieldnames, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, escapechar='\\')
        writer.writeheader()

        for row in reader:
            trad = row.get("traditional", "")
            
            if trad in treebank_valid:
                valid_pos_set = treebank_valid[trad]
                
                # Filter leipzig
                l_pos_str = row.get("leipzig_pos", "")
                if l_pos_str:
                    l_pos_list = [p.strip().upper() for p in l_pos_str.split("|") if p.strip()]
                    kept_l_pos = [p for p in l_pos_list if p in valid_pos_set]
                    if len(kept_l_pos) != len(l_pos_list):
                        row["leipzig_pos"] = " | ".join(sorted(kept_l_pos))
                        new_freq = sum(leipzig_freqs[trad].get(p, 0) for p in kept_l_pos)
                        row["leipzig_freq"] = str(new_freq) if new_freq > 0 else ""
                        if not row["leipzig_pos"]:
                            row["leipzig_freq"] = ""
                
                # Filter intercorp
                i_pos_str = row.get("intercorp_pos", "")
                if i_pos_str:
                    i_pos_list = [p.strip().upper() for p in i_pos_str.split("|") if p.strip()]
                    kept_i_pos = [p for p in i_pos_list if p in valid_pos_set]
                    if len(kept_i_pos) != len(i_pos_list):
                        row["intercorp_pos"] = " | ".join(sorted(kept_i_pos))
                        new_freq = sum(intercorp_freqs[trad].get(p, 0) for p in kept_i_pos)
                        row["intercorp_freq"] = str(new_freq) if new_freq > 0 else ""
                        if not row["intercorp_pos"]:
                            row["intercorp_freq"] = ""
            
            writer.writerow(row)

if __name__ == "__main__":
    main()
