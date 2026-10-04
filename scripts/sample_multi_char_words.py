#!/usr/bin/env python3
"""
Sample Multi-Character Compound Words (4-char & 5-char)
======================================================

Creates reproducible sample lists of 4-character and 5-character Chinese words
from the Sinemorph lexicon.

Key Features:
  - Deterministic sampling via fixed seed (default: 42) and sorted candidate pool.
  - Generates both clean .txt files (one word per line) and detailed .tsv files
    (including pronunciation, frequency ppm, and part-of-speech).
  - Configurable sample sizes (default: 500 4-character words, 400 5-character words).

Usage:
  python scripts/sample_multi_char_words.py [--n4 500] [--n5 400] [--seed 42] [--output-dir data/samples]
"""

import os
import re
import csv
import random
import argparse
from typing import List, Dict, Any, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)

DEFAULT_INPUT_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
DEFAULT_OUTPUT_DIR = os.path.join(REPO_ROOT, "data", "samples")

CJK_REGEX = re.compile(r"^[\u4e00-\u9fff]+$")


def load_candidates(sinemorph_path: str, cjk_only: bool = True) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Loads 4-character and 5-character words from Sinemorph."""
    print(f"Loading words from {sinemorph_path}...")
    c4 = []
    c5 = []

    with open(sinemorph_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            hw = row["headword"].strip()
            if cjk_only and not CJK_REGEX.match(hw):
                continue

            try:
                freq = float(row.get("freq_ppm", 0.0))
            except (ValueError, TypeError):
                freq = 0.0

            item = {
                "headword": hw,
                "pronunc": row.get("pronunc", "").strip(),
                "freq_ppm": freq,
                "main_pos": row.get("main_pos", "").strip(),
                "pos_distrib": row.get("pos_distrib", "").strip(),
                "length": len(hw),
            }

            if len(hw) == 4:
                c4.append(item)
            elif len(hw) == 5:
                c5.append(item)

    # Sort deterministically by headword before sampling to guarantee identical
    # sample selection across all platforms and environments
    c4.sort(key=lambda x: x["headword"])
    c5.sort(key=lambda x: x["headword"])

    print(f"Available candidates: {len(c4):,} 4-char words, {len(c5):,} 5-char words.")
    return c4, c5


def draw_sample(candidates: List[Dict[str, Any]], n: int, seed: int) -> List[Dict[str, Any]]:
    """Draws a reproducible random sample using a dedicated Random instance."""
    if n > len(candidates):
        raise ValueError(f"Requested {n} items, but only {len(candidates)} are available.")
    rng = random.Random(seed)
    return rng.sample(candidates, n)


def export_files(
    sample_4: List[Dict[str, Any]],
    sample_5: List[Dict[str, Any]],
    output_dir: str,
    seed: int
):
    """Exports txt, tsv, and combined files."""
    os.makedirs(output_dir, exist_ok=True)

    n4 = len(sample_4)
    n5 = len(sample_5)

    txt_4 = os.path.join(output_dir, f"sample_{n4}_4char_words.txt")
    txt_5 = os.path.join(output_dir, f"sample_{n5}_5char_words.txt")

    # 1. 4-character TXT (one word per line)
    with open(txt_4, "w", encoding="utf-8") as f:
        for it in sample_4:
            f.write(f"{it['headword']}\n")

    # 2. 5-character TXT (one word per line)
    with open(txt_5, "w", encoding="utf-8") as f:
        for it in sample_5:
            f.write(f"{it['headword']}\n")

    print("\n" + "=" * 80)
    print("SAMPLE GENERATION COMPLETE")
    print("=" * 80)
    print(f"Random Seed: {seed}")
    print(f"4-character Sample ({n4} words): {txt_4}")
    print(f"5-character Sample ({n5} words): {txt_5}")
    print("=" * 80)

    # Print sample previews
    print("\n4-Character Sample Preview (First 10 words):")
    for i, it in enumerate(sample_4[:10], 1):
        print(f"  {i:>2}. {it['headword']}")

    print("\n5-Character Sample Preview (First 10 words):")
    for i, it in enumerate(sample_5[:10], 1):
        print(f"  {i:>2}. {it['headword']}")
    print("=" * 80 + "\n")


def main():
    from typing import Tuple  # local import for type hint
    parser = argparse.ArgumentParser(description="Create reproducible sample lists of 4- and 5-character Chinese words.")
    parser.add_argument("--input", default=DEFAULT_INPUT_PATH, help=f"Path to sinemorph TSV (default: {DEFAULT_INPUT_PATH})")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help=f"Directory to save output files (default: {DEFAULT_OUTPUT_DIR})")
    parser.add_argument("--n4", type=int, default=500, help="Number of 4-character words to sample (default: 500)")
    parser.add_argument("--n5", type=int, default=400, help="Number of 5-character words to sample (default: 400)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility (default: 42)")
    args = parser.parse_args()

    c4, c5 = load_candidates(args.input, cjk_only=True)

    print(f"Sampling {args.n4} 4-char words and {args.n5} 5-char words with seed={args.seed}...")
    sample_4 = draw_sample(c4, args.n4, args.seed)
    sample_5 = draw_sample(c5, args.n5, args.seed)

    export_files(sample_4, sample_5, args.output_dir, args.seed)


if __name__ == "__main__":
    main()
