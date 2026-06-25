#!/usr/bin/env python3
"""
Filters the unified lemmas TSV by removing words that appear in any of the
CEDICT filter proposal lists (idioms, variants, literary-only, used-in, numerals).

Each proposal file is a tab-separated file where the first column is the
traditional Chinese form of the word to remove.

Usage:
    python filter_cedict_proposals.py \
        --input <input.tsv> \
        --output <output.tsv> \
        --proposals <file1.tsv> [<file2.tsv> ...]
"""

import argparse
import sys
import opencc

t2s = opencc.OpenCC('t2s')

def load_blocklist(filepaths: list[str]) -> set[str]:
    """Load all words from the first column of each proposal TSV."""
    blocklist = set()
    for path in filepaths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n\r")
                if not line:
                    continue
                word = line.split("\t")[0].strip()
                if word:
                    blocklist.add(t2s.convert(word))
    return blocklist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Input unified TSV file")
    parser.add_argument("--output", required=True, help="Output filtered TSV file")
    parser.add_argument(
        "--proposals",
        nargs="+",
        required=True,
        help="One or more filter-proposal TSV files (word in column 1)",
    )
    args = parser.parse_args()

    print(f"Loading blocklists from {len(args.proposals)} proposal file(s)...")
    blocklist = load_blocklist(args.proposals)
    print(f"  Total words in blocklist: {len(blocklist)}")

    removed = 0
    kept = 0

    with open(args.input, encoding="utf-8") as fin, open(
        args.output, "w", encoding="utf-8"
    ) as fout:
        header = fin.readline()
        fout.write(header)
        col_names = header.rstrip("\n\r").split("\t")

        # The primary key is always "simplified" (first column)
        try:
            simp_idx = col_names.index("simplified")
        except ValueError:
            simp_idx = 0

        for line in fin:
            cols = line.rstrip("\n\r").split("\t")
            word = cols[simp_idx] if len(cols) > simp_idx else ""
            if word in blocklist:
                removed += 1
            else:
                fout.write(line)
                kept += 1

    print(f"  Removed: {removed}  Kept: {kept}")
    print(f"Written to {args.output}")


if __name__ == "__main__":
    main()
