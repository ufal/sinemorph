"""
Merges individual standardized TSVs into a single, wide unified schema by SIMPLIFIED KEY ONLY.
"""

import csv
import sys
import argparse
from collections import defaultdict
import os

maxInt = sys.maxsize
while True:
    try:
        csv.field_size_limit(maxInt)
        break
    except OverflowError:
        maxInt = int(maxInt / 10)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--cedict")
    parser.add_argument("--intercorp")
    parser.add_argument("--leipzig")
    parser.add_argument("--moedict")
    parser.add_argument("--wiktionary")
    args = parser.parse_args()

    sources_config = [
        ("cedict", args.cedict),
        ("moedict", args.moedict),
        ("wiktionary", args.wiktionary),
        ("intercorp", args.intercorp),
        ("leipzig", args.leipzig),
    ]

    combined_data = defaultdict(dict)
    source_headers = {}
    all_keys = set()

    for name, path in sources_config:
        if not path or not os.path.exists(path):
            continue
        
        print(f"Reading {name} from {path}...")
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            headers = [h for h in reader.fieldnames if h != "simplified"]
            source_headers[name] = headers
            
            for row in reader:
                simp = row["simplified"]
                all_keys.add(simp)
                for h in headers:
                    if h == "traditional":
                        col_name = "traditional"
                    else:
                        col_name = f"{name}_{h}"
                    
                    v1 = combined_data[simp].get(col_name, "")
                    v2 = row[h]
                    if not v1:
                        combined_data[simp][col_name] = v2
                    elif v2 and v1 != v2:
                        if h == "freq":
                            freq1 = int(v1) if v1 and v1.isdigit() else 0
                            freq2 = int(v2) if v2 and v2.isdigit() else 0
                            combined_data[simp][col_name] = str(freq1 + freq2)
                        else:
                            if v2 not in v1.split(" | "):
                                combined_data[simp][col_name] = v1 + " | " + v2

    final_headers = ["simplified", "traditional"]
    for name, _ in sources_config:
        if name in source_headers:
            for h in source_headers[name]:
                if h == "traditional": continue
                final_headers.append(f"{name}_{h}")

    print(f"Merging {len(all_keys)} entities into {args.output}...")
    with open(args.output, "w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=final_headers, delimiter="\t")
        writer.writeheader()
        
        for key in sorted(list(all_keys)):
            row_out = {"simplified": key}
            for col in final_headers:
                if col == "simplified":
                    continue
                row_out[col] = combined_data[key].get(col, "")
            writer.writerow(row_out)

    print("Done!")

if __name__ == "__main__":
    main()
