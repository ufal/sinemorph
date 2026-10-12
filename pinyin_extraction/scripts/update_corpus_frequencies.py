#!/usr/bin/env python3
"""
Updates sinemorph-0.6.tsv directly with refreshed empirical corpus frequencies,
POS distributions, and dominant UPOS tags derived from the re-parsed Leipzig
and Intercorp frequency lists.
"""

import os
import csv
import shutil
import argparse
from collections import defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

DEFAULT_SINEMORPH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
DEFAULT_PINYIN_SINEMORPH = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")
DEFAULT_LEIPZIG_FREQ = os.path.join(REPO_ROOT, "data", "processed", "leipzig", "leipzig_pos_frequencies.tsv")
DEFAULT_INTERCORP_FREQ = os.path.join(REPO_ROOT, "data", "processed", "intercorp", "intercorp_pos_frequencies.tsv")

VALID_UPOS = {
    'ADJ', 'ADV', 'INTJ', 'NOUN', 'PROPN', 'VERB',
    'ADP', 'AUX', 'CCONJ', 'DET', 'NUM', 'PART', 'PRON', 'SCONJ',
    'PUNCT', 'SYM', 'X'
}

def main():
    parser = argparse.ArgumentParser(description="Update Sinemorph 0.6 corpus frequencies and POS distributions.")
    parser.add_argument("--sinemorph", default=DEFAULT_SINEMORPH, help="Path to root sinemorph-0.6.tsv")
    parser.add_argument("--pinyin-sinemorph", default=DEFAULT_PINYIN_SINEMORPH, help="Path to pinyin_extraction sinemorph_0.6_final.tsv")
    parser.add_argument("--leipzig-freq", default=DEFAULT_LEIPZIG_FREQ, help="Path to leipzig_pos_frequencies.tsv")
    parser.add_argument("--intercorp-freq", default=DEFAULT_INTERCORP_FREQ, help="Path to intercorp_pos_frequencies.tsv")
    args = parser.parse_args()

    print("==================================================")
    print("Updating Sinemorph 0.6 Corpus Frequencies & UPOS")
    print("==================================================")

    # 1. Backup existing root dataset
    if os.path.exists(args.sinemorph):
        backup_path = args.sinemorph + ".bak"
        shutil.copy2(args.sinemorph, backup_path)
        print(f"Created safety backup at: {backup_path}")

    # 2. Load corpus frequencies
    print(f"Loading Leipzig frequencies from: {args.leipzig_freq}...")
    leipzig_counts = defaultdict(lambda: defaultdict(int))
    with open(args.leipzig_freq, 'r', encoding='utf-8') as f:
        next(f)
        for line in f:
            parts = line.strip().split('\t')
            if len(parts) >= 3:
                w, pos, cnt = parts[0], parts[1], int(parts[2])
                leipzig_counts[w][pos] += cnt

    print(f"Loading Intercorp frequencies from: {args.intercorp_freq}...")
    intercorp_counts = defaultdict(lambda: defaultdict(int))
    with open(args.intercorp_freq, 'r', encoding='utf-8') as f:
        next(f)
        for line in f:
            parts = line.strip().split('\t')
            if len(parts) >= 3:
                w, pos, cnt = parts[0], parts[1], int(parts[2])
                intercorp_counts[w][pos] += cnt

    total_leipzig = sum(sum(p.values()) for p in leipzig_counts.values())
    total_intercorp = sum(sum(p.values()) for p in intercorp_counts.values())
    total_corpus_size = total_leipzig + total_intercorp

    print(f"Total tokens in Leipzig:   {total_leipzig:,}")
    print(f"Total tokens in Intercorp: {total_intercorp:,}")
    print(f"Total corpus size:         {total_corpus_size:,}")

    # 3. Read current sinemorph-0.6.tsv
    with open(args.sinemorph, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        rows = list(reader)

    print(f"Total input headwords:     {len(rows):,}")

    updated_rows = []
    ppm_changed = 0
    dist_changed = 0
    pos_changed = 0
    attested_count = 0

    for r in rows:
        hw = r['headword'].strip()
        pronunc = r['pronunc'].strip()
        old_ppm = float(r['freq_ppm'] or 0.0)
        old_pos = r['main_pos'].strip()
        old_dist = r['pos_distrib'].strip()

        # Combine counts across Intercorp and Leipzig
        pos_map = defaultdict(int)
        for pos, count in intercorp_counts.get(hw, {}).items():
            pos_map[pos] += count
        for pos, count in leipzig_counts.get(hw, {}).items():
            pos_map[pos] += count

        cnt = sum(pos_map.values())
        if cnt > 0:
            attested_count += 1
            new_ppm = round(1000000.0 * cnt / total_corpus_size, 2)
            dist_pairs = [
                f"{pos}:{round(c / cnt, 2)}"
                for pos, c in sorted(pos_map.items(), key=lambda x: x[1], reverse=True)
                if c / cnt >= 0.05
            ]
            new_dist = "|".join(dist_pairs)

            dominant_pos = max(pos_map, key=pos_map.get)
            dominant_pct = pos_map[dominant_pos] / cnt

            # Determine main_pos
            if dominant_pct >= 0.85 and dominant_pos in VALID_UPOS:
                new_pos = dominant_pos
            elif old_pos not in pos_map and dominant_pos in VALID_UPOS:
                new_pos = dominant_pos
            elif old_pos in VALID_UPOS:
                new_pos = old_pos
            else:
                new_pos = dominant_pos
        else:
            new_ppm = 0.0
            new_dist = ""
            new_pos = old_pos

        if abs(new_ppm - old_ppm) > 0.001:
            ppm_changed += 1
        if new_dist != old_dist:
            dist_changed += 1
        if new_pos != old_pos:
            pos_changed += 1

        updated_rows.append({
            'headword': hw,
            'pronunc': pronunc,
            'freq_ppm': new_ppm,
            'main_pos': new_pos,
            'pos_distrib': new_dist
        })

    # Sort descending by freq_ppm, then alphabetically by headword
    updated_rows.sort(key=lambda x: (-x['freq_ppm'], x['headword']))

    # 4. Write updated dataset to both targets
    fieldnames = ['headword', 'pronunc', 'freq_ppm', 'main_pos', 'pos_distrib']
    targets = [args.sinemorph]
    if os.path.exists(os.path.dirname(args.pinyin_sinemorph)):
        targets.append(args.pinyin_sinemorph)

    for dest in targets:
        with open(dest, 'w', encoding='utf-8', newline='\n') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter='\t')
            writer.writeheader()
            for r in updated_rows:
                writer.writerow(r)
        print(f"Successfully saved updated deliverable: {dest}")

    print("\n--------------------------------------------------")
    print(f"Total headwords processed: {len(updated_rows):,}")
    print(f"Headwords attested in corpus: {attested_count:,} ({(attested_count/len(updated_rows))*100:.1f}%)")
    print(f"ppm changed:               {ppm_changed:,}")
    print(f"pos_distrib changed:       {dist_changed:,}")
    print(f"main_pos updated:          {pos_changed:,}")
    print("--------------------------------------------------")
    print("Update complete!")

if __name__ == "__main__":
    main()
