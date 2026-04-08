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

        reader = csv.reader(fin, delimiter="\t")
        writer = csv.writer(fout, delimiter="\t")

        headers = next(reader, None)
        meaning_en_idx = -1
        if headers:
            writer.writerow(headers)
            try:
                meaning_en_idx = headers.index("meaning_en")
            except ValueError:
                pass

        for row in reader:
            if not row:
                continue
            total_count += 1
            trad = row[0]
            if trad in filter_morphs:
                removed_error_morphs += 1
                continue
            if len(trad) > 3:
                removed_phrases += 1
                continue
            if (
                meaning_en_idx != -1
                and meaning_en_idx < len(row)
                and "used in" in row[meaning_en_idx].lower()
            ):
                removed_used_in += 1
                continue
            writer.writerow(row)

    print(f"Updated {temp_tsv}.")


if __name__ == "__main__":
    main()
