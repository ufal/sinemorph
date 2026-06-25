import argparse
import re
import csv
from collections import defaultdict
from opencc import OpenCC
from extract_utils import clean_list, clean_meaning, write_extracted_data

# Initialize OpenCC for Traditional to Simplified conversion
t2s = OpenCC('t2s')

def parse_moedict(input_path):
    headers = ["simplified", "traditional", "pinyin", "bopomofo", "meaning_zh", "pos", "synonyms", "antonyms"]
    data = defaultdict(list)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                trad = row.get("字詞名")
                if not trad:
                    continue
                
                pos = []
                m_zh = []
                meaning_str = row.get("釋義", "")
                if meaning_str:
                    m_zh.append(meaning_str)
                    pos_matches = re.findall(r"\[(.*?)\]", meaning_str)
                    if pos_matches:
                        pos.extend(pos_matches)

                simp = t2s.convert(trad)
                data[simp].append({
                    "simplified": simp,
                    "traditional": trad if trad != simp else "",
                    "pinyin": row.get("漢語拼音", ""),
                    "bopomofo": row.get("注音一式", ""),
                    "meaning_zh": clean_meaning(m_zh),
                    "pos": clean_list(pos),
                    "synonyms": row.get("相似詞", ""),
                    "antonyms": row.get("相反詞", "")
                })
    except FileNotFoundError:
        print(f"Warning: {input_path} not found.")
    return headers, data

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    print(f"Extracting Moedict from {args.input}...")
    headers, data = parse_moedict(args.input)
    write_extracted_data(data, headers, args.output)
    print(f"Done! Extracted {len(data)} unique simplified lemmas to {args.output}")

if __name__ == "__main__":
    main()
