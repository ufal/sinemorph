import argparse
import re
from collections import defaultdict
from extract_utils import clean_meaning, write_extracted_data
from opencc import OpenCC

def parse_cedict(input_path):
    t2s = OpenCC('t2s')
    headers = ["simplified", "traditional", "pinyin", "meaning_en"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                match = re.match(r"^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/", line)
                if match:
                    trad, simp_raw, pinyin, meaning = match.groups()
                    simp = t2s.convert(simp_raw)
                    data[simp].append({
                        "simplified": simp,
                        "traditional": trad if trad != simp else "",
                        "pinyin": pinyin,
                        "meaning_en": clean_meaning(meaning.split("/"))
                    })
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    print(f"Extracting CEDICT from {args.input}...")
    headers, data = parse_cedict(args.input)
    write_extracted_data(data, headers, args.output)
    print(f"Done! Extracted {len(data)} unique simplified lemmas to {args.output}")

if __name__ == "__main__":
    main()
