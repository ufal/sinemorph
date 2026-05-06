"""
Filters noise from the cleaned Leipzig sentences.
"""

import argparse
import os
import re

def main():
    parser = argparse.ArgumentParser(description="Filter noise from Leipzig sentences")
    parser.add_argument("--input", required=True, help="Input clean sentences file")
    parser.add_argument("--output", required=True, help="Output filtered sentences file")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: Input file {args.input} not found.")
        return

    # Regex for Japanese Hiragana/Katakana
    jp_regex = re.compile(r'[\u3040-\u30ff\u31f0-\u31ff]')
    
    # Regex for leading punctuation. Strip anything that isn't a CJK character, letter, or number from the start.
    leading_punct = re.compile(r'^[^a-zA-Z0-9\u4e00-\u9fff\u3400-\u4dbf]+')

    print(f"Reading {args.input}...")
    
    total = 0
    kept = 0
    dropped = 0
    
    with open(args.input, "r", encoding="utf-8") as infile, \
         open(args.output, "w", encoding="utf-8") as outfile:
        for line in infile:
            total += 1
            line = line.strip()
            if not line:
                dropped += 1
                continue
                
            # Drop Japanese
            if jp_regex.search(line):
                dropped += 1
                continue
                
            # Check ASCII ratio (e.g. >50% foreign words/numbers)
            ascii_chars = sum(1 for c in line if ord(c) < 128)
            if len(line) > 0 and ascii_chars / len(line) > 0.5:
                dropped += 1
                continue
                
            # Strip leading punctuation
            cleaned_line = leading_punct.sub('', line).strip()
            
            # Check length after stripping
            if len(cleaned_line) < 4:
                dropped += 1
                continue
                
            outfile.write(cleaned_line + "\n")
            kept += 1
            
            if total % 100000 == 0:
                print(f"Processed {total} lines...")
                
    print(f"Done! Filtered {total} sentences.")
    print(f"Kept: {kept} ({(kept/total)*100:.2f}%)")
    print(f"Dropped: {dropped} ({(dropped/total)*100:.2f}%)")

if __name__ == "__main__":
    main()
