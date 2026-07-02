"""
Merges individual standardized TSVs into a single, wide unified schema.
"""

import csv
import sys
import argparse
from collections import defaultdict

# Increase CSV structural limits
maxInt = sys.maxsize
while True:
    try:
        csv.field_size_limit(maxInt)
        break
    except OverflowError:
        maxInt = int(maxInt / 10)

import os
import re

def normalize_pinyin(p):
    """Normalize pinyin for comparison (lowercase, no spaces, no tone marks/numbers/brackets)."""
    if not p: return ""
    p = p.lower().replace(" ", "")
    # Handle ü conversion
    p = p.replace("ü", "u").replace("v", "u")
    # Remove tone marks
    p = p.replace("ā", "a").replace("á", "a").replace("ǎ", "a").replace("à", "a")
    p = p.replace("ē", "e").replace("é", "e").replace("ě", "e").replace("è", "e")
    p = p.replace("ī", "i").replace("í", "i").replace("ǐ", "i").replace("ì", "i")
    p = p.replace("ō", "o").replace("ó", "o").replace("ǒ", "o").replace("ò", "o")
    p = p.replace("ū", "u").replace("ú", "u").replace("ǔ", "u").replace("ù", "u")
    # Remove anything that isn't a-z
    p = re.sub(r"[^a-z]", "", p)
    return p

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--cedict")
    parser.add_argument("--intercorp")
    parser.add_argument("--leipzig")
    parser.add_argument("--moedict")
    parser.add_argument("--wiktionary")
    args = parser.parse_args()

    # Define sources and whether they have pinyin
    sources_config = [
        ("cedict", args.cedict, True),
        ("moedict", args.moedict, True),
        ("wiktionary", args.wiktionary, True),
        ("intercorp", args.intercorp, False),
        ("leipzig", args.leipzig, False),
    ]

    # Data structure: (simplified, normalized_pinyin) -> {source_prefixed_col: value}
    combined_data = defaultdict(dict)
    # Track headers for each source
    source_headers = {}
    # Track all unique (simp, norm_pinyin) keys
    all_keys = set()
    simp_to_keys = defaultdict(list)
    # For sources without pinyin, we'll store them temporarily: name -> simp -> [rows]
    non_pinyin_data = defaultdict(lambda: defaultdict(list))

    for name, path, has_pinyin in sources_config:
        if not path or not os.path.exists(path):
            continue
        
        print(f"Reading {name} from {path}...")
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            headers = [h for h in reader.fieldnames if h != "simplified"]
            source_headers[name] = headers
            
            for row in reader:
                simp = row["simplified"]
                if has_pinyin:
                    raw_pinyin = row.get("pinyin", "")
                    pinyin_parts = []
                    # Handle multiple pinyins (e.g. Wiktionary) separated by " | " or handle empty strings
                    if raw_pinyin:
                        clean_pinyin = re.sub(r'\(.*?\)', '', raw_pinyin)
                        pinyin_parts = [p.strip() for p in clean_pinyin.split(" | ") if p.strip()]
                    
                    target_keys = []
                    if not pinyin_parts:
                        # Treat as non-pinyin: match all existing keys for this simp
                        target_keys = list(simp_to_keys[simp])
                    else:
                        normalized_parts = [normalize_pinyin(p) for p in pinyin_parts]
                        # Find all existing keys that match
                        for norm_p in normalized_parts:
                            if (simp, norm_p) in all_keys:
                                target_keys.append((simp, norm_p))
                    
                    # If no match is found, fallback to the first normalized pinyin
                    if not target_keys:
                        target_keys = [(simp, normalized_parts[0] if pinyin_parts else "")]
                        
                    # Now update the data for all target keys
                    for key in target_keys:
                        if key not in all_keys:
                            all_keys.add(key)
                            simp_to_keys[simp].append(key)
                        for h in headers:
                            if h == "traditional":
                                col_name = "traditional"
                            else:
                                col_name = f"{name}_{h}"
                            
                            v1 = combined_data[key].get(col_name, "")
                            v2 = row[h]
                            if not v1:
                                combined_data[key][col_name] = v2
                            elif v2 and v1 != v2:
                                # Concatenate unique traditional forms or other text fields
                                if v2 not in v1.split(" | "):
                                    combined_data[key][col_name] = v1 + " | " + v2
                else:
                    non_pinyin_data[name][simp].append(row)

    # Now handle non-pinyin sources by matching them to all entities with the same simplified characters
    known_simps = set(simp_to_keys.keys())
    for name in non_pinyin_data:
        for simp in non_pinyin_data[name]:
            if simp not in known_simps:
                key = (simp, "")
                all_keys.add(key)
                simp_to_keys[simp].append(key)
                known_simps.add(simp)
    
    # Fill non-pinyin data into combined_data
    for name in non_pinyin_data:
        headers = source_headers[name]
        for simp, rows in non_pinyin_data[name].items():
            matching_keys = simp_to_keys[simp]
            for key in matching_keys:
                for row in rows:
                    for h in headers:
                        if h == "traditional":
                            col_name = "traditional"
                        else:
                            col_name = f"{name}_{h}"
                        
                        v1 = combined_data[key].get(col_name, "")
                        v2 = row[h]
                        if not v1:
                            combined_data[key][col_name] = v2
                        elif v2 and v1 != v2:
                            if h == "freq":
                                freq1 = int(v1) if v1 and v1.isdigit() else 0
                                freq2 = int(v2) if v2 and v2.isdigit() else 0
                                combined_data[key][col_name] = str(freq1 + freq2)
                            else:
                                if v2 not in v1.split(" | "):
                                    combined_data[key][col_name] = v1 + " | " + v2

    # Final headers
    final_headers = ["simplified", "traditional", "normalized_pronunciation"]
    for name, _, _ in sources_config:
        if name in source_headers:
            for h in source_headers[name]:
                if h == "traditional": continue
                final_headers.append(f"{name}_{h}")

    print(f"Merging {len(all_keys)} entities into {args.output}...")
    with open(args.output, "w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=final_headers, delimiter="\t")
        writer.writeheader()
        
        for key in sorted(list(all_keys)):
            row_out = {"simplified": key[0], "normalized_pronunciation": key[1]}
            for col in final_headers:
                if col in ["simplified", "normalized_pronunciation"]:
                    continue
                row_out[col] = combined_data[key].get(col, "")
            writer.writerow(row_out)

    print("Done!")

if __name__ == "__main__":
    import os
    main()
