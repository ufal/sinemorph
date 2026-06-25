"""
Applies the bad morph list to remove noisy entries from the unified dataset.
"""

import csv
import os
import argparse

def main():
    parser = argparse.ArgumentParser(description="Filter unified TSV based on a character list.")
    parser.add_argument("--input", required=True, help="Input unified TSV file")
    parser.add_argument("--output", required=True, help="Output filtered TSV file")
    parser.add_argument("--filter-list", required=True, help="TXT file containing characters to filter")
    args = parser.parse_args()

    filter_file = args.filter_list
    if not os.path.exists(filter_file):
        print(f"Filter morphs list not found: {filter_file}")
        return

    with open(filter_file, "r", encoding="utf-8") as f:
        filter_morphs = {line.strip() for line in f if line.strip()}

    print(f"Loaded {len(filter_morphs)} characters to filter.")

    unified_tsv = args.input
    temp_tsv = args.output

    if not os.path.exists(unified_tsv):
        print(f"{unified_tsv} not found.")
        return

    removed_error_morphs = 0
    removed_phrases = 0
    removed_used_in = 0
    total_count = 0

    with open(unified_tsv, "r", encoding="utf-8") as fin, open(
        temp_tsv, "w", encoding="utf-8", newline=""
    ) as fout:

        reader = csv.DictReader(fin, delimiter="\t")
        headers = reader.fieldnames
        writer = csv.DictWriter(fout, fieldnames=headers, delimiter="\t")
        writer.writeheader()

        for row in reader:
            if not row:
                continue
            total_count += 1
            simp = row["simplified"]

            # 1. Filter by bad morphs list
            if simp in filter_morphs:
                removed_error_morphs += 1
                continue

            # 2. Filter by length (keep shorter than 6)
            if len(simp) >= 6:
                removed_phrases += 1
                continue

            # 3. Filter by CEDICT "used in" marker
            cedict_meaning = row.get("cedict_meaning_en", "").lower()
            if "used in" in cedict_meaning:
                removed_used_in += 1
                continue

            # 4. Filter by Wiktionary tags (archaic, slang, colloquial, obsolete)
            wikt_tags = row.get("wiktionary_tags", "").lower()
            if any(t in wikt_tags for t in ["colloquial", "archaic", "slang", "obsolete", "dialectal", "historical", "vulgar"]):
                continue

            writer.writerow(row)

    print(f"Updated {temp_tsv}.")


if __name__ == "__main__":
    main()
