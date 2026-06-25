"""
Parses the new CSV annotations to output a list of bad morphs.
"""

import argparse
import sys
import csv
import opencc

t2s = opencc.OpenCC('t2s')

def main():
    parser = argparse.ArgumentParser(description="Extract bad morphs from the new CSV annotation file.")
    parser.add_argument("--input", required=True, help="Input CSV annotation file")
    parser.add_argument("--output", required=True, help="Output file for bad morphs list")
    args = parser.parse_args()

    bad_morphs = set()

    with open(args.input, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for line_num, row in enumerate(reader, 1):
            if not row:
                continue
            
            # The columns mapping:
            # 0: abc character
            # 1: a character
            # 2: b character
            # 3: c character
            # 4: ab character
            # 5: bc character
            # 6: abc word-formation process
            # 7: a annotation
            # 8: b annotation
            # 9: c annotation
            # 10: ab annotation
            # 11: bc annotation
            if len(row) < 12:
                continue
            
            # Helper to check if a character component is a bad morph (i.e. annotation != 'f')
            # 1-character portions (a, b, c)
            for char_idx, ann_idx in [(1, 7), (2, 8), (3, 9)]:
                char_val = row[char_idx].strip()
                ann_val = row[ann_idx].strip().lower()
                if char_val and ann_val != 'f':
                    bad_morphs.add(t2s.convert(char_val))

            # 2-character portions (ab, bc)
            for char_idx, ann_idx in [(4, 10), (5, 11)]:
                char_val = row[char_idx].strip()
                ann_val = row[ann_idx].strip().lower()
                if char_val and ann_val != 'f':
                    bad_morphs.add(t2s.convert(char_val))

    with open(args.output, "w", encoding="utf-8", newline="\n") as f:
        for morph in sorted(list(bad_morphs)):
            f.write(morph + "\n")

    print(f"Extraction complete. Found {len(bad_morphs)} unique bad morphs.")

if __name__ == "__main__":
    main()

