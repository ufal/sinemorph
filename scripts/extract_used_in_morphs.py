import re
import sys
import os

def extract_used_in(input_file, output_file):
    print(f"Extracting 'used in' forms from {input_file}...")
    
    # Pattern to find 'used in' followed by wordforms (Hanzi, pipes)
    # It stops at pinyin brackets [ ] or other descriptions ( )
    pattern = re.compile(r"used in\s+([^\s\[\(]+)")
    
    results = []
    
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
                
            cols = line.split('\t')
            if len(cols) < 2:
                continue
                
            morph = cols[0]
            definition = cols[-1] # Definition is usually the last column
            
            match = pattern.search(definition)
            if match:
                wordforms = match.group(1)
                # Filter to ensure we actually got something that looks like a Chinese wordform
                # (allowing pipes for variants)
                if re.search(r'[\u4e00-\u9fff]', wordforms):
                    results.append((morph, wordforms))
                    
    print(f"Found {len(results)} matches.")
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("morph\tmorpheme_wordforms\n")
        for morph, forms in results:
            f.write(f"{morph}\t{forms}\n")
            
    print(f"Results written to {output_file}")

if __name__ == "__main__":
    input_p = "data/raw/cedict/filter-proposals/grep-used_in.tsv"
    output_p = "data/morphemes/used_in_morphs.tsv"
    os.makedirs(os.path.dirname(output_p), exist_ok=True)
    extract_used_in(input_p, output_p)
