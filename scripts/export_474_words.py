#!/usr/bin/env python3
"""
Export 474 Held-Off Ambiguous 3-Character Compounds to a Text File
=================================================================

Extracts the exact 474 held-off 3-character compounds (words where both AB and BC
exist in the lexicon and were held off during initial bracketing) and outputs them
to a clean plain text (.txt) file, one word per line.

Usage:
  python scripts/export_474_words.py [--output PATH] [--script {trad,simp,both}]
"""

import os
import sys
import csv
import argparse
from typing import List, Dict, Any

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
except ImportError:
    t2s = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)

DEFAULT_VIKI_PATH = os.path.join(
    REPO_ROOT, "data", "raw", "error_morph_removal",
    "Tříznaková slova a existence jejich podřetězců jako samostatných slov - new ann. for B..csv"
)
DEFAULT_HELD_OFF_PATH = os.path.join(REPO_ROOT, "neo4j", "output", "held_off_ambiguous_compounds.tsv")
DEFAULT_DERIVATIONS_PATH = os.path.join(REPO_ROOT, "neo4j", "output", "word_base_derivations.tsv")
DEFAULT_OUTPUT_TXT = os.path.join(REPO_ROOT, "neo4j", "output", "held_off_474_words.txt")
SECONDARY_OUTPUT_TXT = os.path.join(REPO_ROOT, "data", "raw", "held_off_474_words.txt")


def load_474_words(
    viki_path: str = DEFAULT_VIKI_PATH,
    held_off_path: str = DEFAULT_HELD_OFF_PATH,
    derivations_path: str = DEFAULT_DERIVATIONS_PATH
) -> List[Dict[str, str]]:
    """Loads and identifies the exact 474 held-off compound cohort."""
    held_off_set = set()
    if os.path.exists(held_off_path):
        with open(held_off_path, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                hw = r['headword'].strip()
                held_off_set.add(hw)
                if t2s:
                    held_off_set.add(t2s.convert(hw))

    our_derivations = {}
    if os.path.exists(derivations_path):
        with open(derivations_path, 'r', encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                hw = r['compound_headword']
                our_derivations[hw] = r
                if t2s:
                    our_derivations[t2s.convert(hw)] = r

    items = []
    seen = set()
    with open(viki_path, 'r', encoding='utf-8') as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or len(row) < 13:
                continue
            w_trad = row[0].strip()
            if len(w_trad) != 3:
                continue

            struct = row[12].strip().replace('[', '').replace(']', '').replace('(', '').replace(')', '').replace('/', '').lower()
            if struct not in ('ab+c', 'a+bc'):
                continue

            w_simp = t2s.convert(w_trad) if t2s else w_trad

            is_resolved = (w_trad in our_derivations) or (w_simp in our_derivations)
            is_held = (w_trad in held_off_set) or (w_simp in held_off_set)

            if is_held and not is_resolved:
                if w_trad in seen:
                    continue
                seen.add(w_trad)
                items.append({
                    'word_trad': w_trad,
                    'word_simp': w_simp,
                    'struct': row[12].strip()
                })

    return items


def export_words(words: List[Dict[str, str]], output_path: str, script_format: str = "trad"):
    """Writes the words to a text file, one per line."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        for w in words:
            if script_format == "trad":
                f.write(f"{w['word_trad']}\n")
            elif script_format == "simp":
                f.write(f"{w['word_simp']}\n")
            elif script_format == "both":
                f.write(f"{w['word_trad']}\t{w['word_simp']}\n")
            else:
                f.write(f"{w['word_trad']}\n")
    print(f"Exported {len(words)} words to: {output_path} (format: {script_format})")


def main():
    parser = argparse.ArgumentParser(description="Export the 474 held-off 3-character compounds to a .txt file.")
    parser.add_argument("--output", default=DEFAULT_OUTPUT_TXT, help=f"Primary output txt path (default: {DEFAULT_OUTPUT_TXT})")
    parser.add_argument("--script", choices=["trad", "simp", "both"], default="trad",
                        help="Script to export: 'trad' (Traditional, default), 'simp' (Simplified), or 'both' (tab-separated)")
    args = parser.parse_args()

    print("Loading 474 held-off compound cohort...")
    words = load_474_words()
    print(f"Found {len(words)} compounds.")

    export_words(words, args.output, script_format=args.script)

    # Also save to secondary path if using default
    if args.output == DEFAULT_OUTPUT_TXT:
        export_words(words, SECONDARY_OUTPUT_TXT, script_format=args.script)


if __name__ == "__main__":
    main()
