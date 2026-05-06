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
SOURCES = [
    ("C", "c", "cedict_pinyin"),
    ("M", "m", "moedict_meaning_zh"),
    ("W", "w", "wiktionary_pos"),
    ("I", "i", "intercorp_freq"),
    ("L", "l", "leipzig_freq"),
]

header_line = sys.stdin.readline().rstrip("\r\n")
col_names = header_line.split("\t")
col_index = {name: i for i, name in enumerate(col_names)}

print(header_line + "\tresource_signature")

for line in sys.stdin:
    line = line.rstrip("\r\n")
    cols = line.split("\t")

    sig = "__"
    for upper, lower, field in SOURCES:
        idx = col_index.get(field)
        # Normalize whitespace when checking presence
        value = re.sub(r"\s+", " ", cols[idx].strip()) if idx is not None and idx < len(cols) else ""
        sig += upper if value else lower

    print(f"{line}\t{sig}")
