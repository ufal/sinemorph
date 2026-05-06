"""
Parses CoNLL-U files to extract frequencies grouped by Part-Of-Speech.
"""

import sys
from collections import defaultdict
import time

def main():
    if len(sys.argv) < 3:
        print("Usage: python extract_pos_frequencies.py <input_conllu> <output_tsv>")
        sys.exit(1)
        
    input_file = sys.argv[1]
    output_file = sys.argv[2]
    
    print(f"Reading {input_file}...")
    start_time = time.time()
    
    # Store counts as (word, pos) -> count
    counts = defaultdict(int)
    line_count = 0
    
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            line_count += 1
            if line_count % 5000000 == 0:
                print(f"Processed {line_count} lines...")
                
            if not line or line.isspace() or line.startswith('#'):
                continue
                
            cols = line.split('\t')
            # A valid word line should have at least 4 columns (ID, FORM, LEMMA, UPOS)
            # ID should be an integer (ignore ranges like 1-2 or decimal nodes like 1.1)
            if len(cols) >= 4 and cols[0].isdigit():
                form = cols[1]
                upos = cols[3]
                counts[(form, upos)] += 1
                
    print(f"Finished reading in {time.time() - start_time:.2f} seconds.")
    print(f"Sorting {len(counts)} unique word-pos pairs...")
    
    # Sort by frequency descending
    sorted_counts = sorted(counts.items(), key=lambda x: x[1], reverse=True)
    
    print(f"Writing results to {output_file}...")
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("word\tpos\tcount\n")
        for (form, upos), count in sorted_counts:
            f.write(f"{form}\t{upos}\t{count}\n")
            
    print("Done!")

if __name__ == "__main__":
    main()
