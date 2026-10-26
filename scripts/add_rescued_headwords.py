#!/usr/bin/env python3
"""
scripts/add_rescued_headwords.py
--------------------------------
Appends the 426 corpus-validated rescued headwords (erroneously pruned by the CEDICT
capitalization filter) into sinemorph-0.6.tsv and pinyin_extraction/output/sinemorph_0.6_final.tsv.
"""

import os
import sys
import csv
import shutil
from collections import defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
sys.path.append(REPO_ROOT)

ROOT_TSV = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
PINYIN_TSV = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")

# Import prepared rescued rows from scratch/prepare_rescued_entries.py
from scratch.prepare_rescued_entries import rescued_rows

def main():
    print("=" * 80)
    print("ADDING RESCUED HEADWORDS TO SINEMORPH-0.6.TSV")
    print("=" * 80)

    # 1. Backups
    for p in [ROOT_TSV, PINYIN_TSV]:
        if os.path.exists(p):
            bak = p + ".bak_pre_rescue"
            shutil.copy2(p, bak)
            print(f"Backed up {p} -> {bak}")

    # 2. Read existing rows
    with open(ROOT_TSV, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        existing_rows = list(reader)

    print(f"Existing rows in sinemorph-0.6.tsv: {len(existing_rows):,}")
    existing_hw = {r["headword"] for r in existing_rows}

    # 3. Filter rescued rows to avoid any existing headword
    to_add = []
    for r in rescued_rows:
        hw = r["headword"]
        if hw in existing_hw:
            continue
        to_add.append({
            "headword": hw,
            "pronunc": r["pronunc"],
            "freq_ppm": r["freq_ppm"],
            "main_pos": r["main_pos"],
            "pos_distrib": r["pos_distrib"]
        })

    print(f"New rescued rows to add: {len(to_add):,}")

    combined_rows = existing_rows + to_add
    # Sort by -freq_ppm, then headword
    combined_rows.sort(key=lambda x: (-float(x["freq_ppm"] or 0.0), x["headword"]))
    print(f"Total rows after merge: {len(combined_rows):,}")

    # 4. Write back
    fieldnames = ["headword", "pronunc", "freq_ppm", "main_pos", "pos_distrib"]
    for dest in [ROOT_TSV, PINYIN_TSV]:
        if os.path.exists(os.path.dirname(dest)):
            with open(dest, "w", encoding="utf-8", newline="\n") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
                writer.writeheader()
                for r in combined_rows:
                    writer.writerow(r)
            print(f"Successfully updated: {dest}")

if __name__ == "__main__":
    main()
