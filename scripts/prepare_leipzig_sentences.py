"""
Extracts and cleans sentences from the raw Leipzig corpus.
"""

import argparse
import os
import opencc

def main():
    parser = argparse.ArgumentParser(description="Prepare Leipzig sentences for UDPipe")
    parser.add_argument("--input", required=True, help="Input raw sentences file")
    parser.add_argument("--output", required=True, help="Output clean sentences file")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: Input file {args.input} not found.")
        return

    # Initialize converter for Simplified to Traditional
    s2t = opencc.OpenCC('s2t')
    
    print(f"Reading {args.input}...")
    
    lines_written = 0
    with open(args.input, "r", encoding="utf-8") as infile, \
         open(args.output, "w", encoding="utf-8") as outfile:
        for line in infile:
            parts = line.strip().split("\t")
            if len(parts) >= 2:
                # The sentence is the second column
                sentence = parts[1].strip()
                
                # Clean up typical Wikipedia artifacts
                sentence = sentence.replace("citation", "").replace("  ", " ").strip()
                
                # Ensure the sentence still has content after cleaning
                if sentence:
                    # Convert to traditional to match GSD models
                    trad_sentence = s2t.convert(sentence)
                    outfile.write(trad_sentence + "\n")
                    lines_written += 1
                    
    print(f"Done! Wrote {lines_written} clean sentences to {args.output}")

if __name__ == "__main__":
    main()
