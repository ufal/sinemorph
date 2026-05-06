"""
Parses the substring analysis to output a definitive list of bad morphs.
"""

import argparse
import sys

def main():
    parser = argparse.ArgumentParser(description="Extract substrings marked as 'No' from the 3-character analysis file.")
    parser.add_argument("--input", required=True, help="Input 3char_words_with_substrings.tsv file")
    parser.add_argument("--output", required=True, help="Output file for bad morphs list")
    args = parser.parse_args()

    bad_morphs = set()

    with open(args.input, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            cells = line.split("\t")
            if len(cells) < 6:
                continue
            
            # The substrings are in cells 1 to 5 (columns 2 to 6)
            # Format: "substring Status" (e.g., "A Yes" or "B No")
            for i in range(1, 6):
                parts = cells[i].strip().split(" ")
                if len(parts) >= 2:
                    status = parts[-1].lower()
                    if status == "no":
                        # The substring itself might contain spaces (unlikely here but safe)
                        morph = " ".join(parts[:-1])
                        bad_morphs.add(morph)

    with open(args.output, "w", encoding="utf-8") as f:
        for morph in sorted(list(bad_morphs)):
            f.write(morph + "\n")

    print(f"Extraction complete. Found {len(bad_morphs)} unique bad morphs.")

if __name__ == "__main__":
    main()
