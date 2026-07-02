#!/usr/bin/env python3

"""
Calculates and appends a resource signature character string indicating which
sources contributed to each lemma.

Signature format (uppercase = present, lowercase = absent):
  C/c  — CEDICT
  M/m  — Moedict
  W/w  — Wiktionary
  I/i  — InterCorp
  L/l  — Leipzig

Example: __CMwIL means CEDICT, Moedict, InterCorp, and Leipzig contributed;
Wiktionary did not.

Reads from stdin, writes to stdout. Expects a header row.
"""

import sys
import re

# Source presence fields: (signature_char, column_name)
# Wiktionary: ignore pinyin/bopomofo (use meaning/pos fields instead)
SOURCES = [
    ("C", "c", ["cedict_pinyin", "cedict_meaning_en"]),
    ("M", "m", ["moedict_pinyin", "moedict_bopomofo", "moedict_meaning_zh", "moedict_pos", "moedict_synonyms", "moedict_antonyms"]),
    ("W", "w", ["wiktionary_pos", "wiktionary_meaning_en", "wiktionary_meaning_zh", "wiktionary_synonyms", "wiktionary_antonyms", "wiktionary_tags"]),
    ("I", "i", ["intercorp_freq", "intercorp_pos"]),
    ("L", "l", ["leipzig_freq", "leipzig_pos"]),
]
import argparse

def main():
    parser = argparse.ArgumentParser(description="Calculates and appends a resource signature character string indicating which sources contributed to each lemma.")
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
        header_line = f_in.readline()
        if not header_line:
            return
        header_line = header_line.rstrip("\r\n")
        col_names = header_line.split("\t")
        col_index = {name: i for i, name in enumerate(col_names)}

        f_out.write(header_line + "\tresource_signature\n")

        for line in f_in:
            line_stripped = line.rstrip("\r\n")
            if not line_stripped:
                continue
            cols = line_stripped.split("\t")

            sig = "__"
            for upper, lower, fields in SOURCES:
                has_value = False
                for field in fields:
                    idx = col_index.get(field)
                    if idx is not None and idx < len(cols):
                        value = re.sub(r"\s+", " ", cols[idx].strip())
                        if value:
                            has_value = True
                            break
                sig += upper if has_value else lower

            f_out.write(f"{line_stripped}\t{sig}\n")
    finally:
        if args.input:
            f_in.close()
        if args.output:
            f_out.close()

if __name__ == "__main__":
    main()
