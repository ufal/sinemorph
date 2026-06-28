import argparse
import re
from collections import defaultdict
from opencc import OpenCC
from extract_utils import write_extracted_data

# Initialize OpenCC for Simplified to Traditional conversion
s2t = OpenCC('s2t')
t2s = OpenCC('t2s')

def parse_intercorp(input_path):
    headers = ["simplified", "traditional", "pos", "freq"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            # Skip the header
            next(f, None)
            for line in f:
                parts = line.strip().split("\t")
                if len(parts) >= 3:
                    # word, pos, count
                    simp = t2s.convert(parts[0].strip())
                    pos = parts[1].strip()
                    freq = parts[2].strip()
                    
                    # Filter for Han characters and meaningful frequency
                    if not re.match(r"^[\u4e00-\u9fff]+$", simp):
                        continue
                    if not freq.isdigit() or int(freq) < 10:
                        continue
                        
                    trad = s2t.convert(simp)
                    data[simp].append({
                        "simplified": simp,
                        "traditional": trad if trad != simp else "",
                        "pos": f"{pos}:{freq}",
                        "freq": freq
                    })
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    print(f"Extracting Intercorp from {args.input}...")
    headers, data = parse_intercorp(args.input)
    write_extracted_data(data, headers, args.output)
    print(f"Done! Extracted {len(data)} unique simplified lemmas to {args.output}")

if __name__ == "__main__":
    main()
