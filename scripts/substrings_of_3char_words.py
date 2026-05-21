#!/usr/bin/env python3

"""
Analyzes 3-character words to find common potentially invalid morphological substrings.
"""


import sys

import argparse
import sys

def main():
    parser = argparse.ArgumentParser(description="Analyze 3-character words to find common potentially invalid morphological substrings.")
    parser.add_argument("--input", help="Input file (defaults to stdin)")
    parser.add_argument("--output", help="Output file (defaults to stdout)")
    args = parser.parse_args()

    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            lines = f.readlines()
    else:
        lines = sys.stdin.readlines()

    mydict = {}
    for line in lines:
        word = line.rstrip()
        mydict[word] = 1

    def in_my_dict(substr):
        if substr in mydict:
            return "Yes"
        else:
            return "No"

    out_lines = []
    for three_char_word in [word for word in mydict if len(word) == 3]:
        first_unigram = three_char_word[0:1]
        second_unigram = three_char_word[1:2]
        third_unigram = three_char_word[2:3]
        first_bigram = three_char_word[0:2]
        second_bigram = three_char_word[1:3]

        substrings = [
            first_unigram,
            second_unigram,
            third_unigram,
            first_bigram,
            second_bigram,
        ]

        out_line = (
            f"{three_char_word}\t"
            + "\t".join([substr + " " + in_my_dict(substr) for substr in substrings])
            + "\t"
            + "".join([in_my_dict(substr) for substr in substrings])
        )
        out_lines.append(out_line)

    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as f:
            for out_line in out_lines:
                f.write(out_line + "\n")
    else:
        for out_line in out_lines:
            print(out_line)

if __name__ == "__main__":
    main()

