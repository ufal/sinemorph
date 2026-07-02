"""
Concatenates individual processed CoNLL-U files into a single unified intercorp_combined.conllu file.
Alphabetically sorts files to ensure deterministic merging, and explicitly excludes the output file.
"""

import os
import glob
import sys

def main():
    chunks_dir = r"data/processed/intercorp/chunks"
    output_dir = r"data/processed/intercorp"
    output_file = os.path.join(output_dir, "intercorp_combined.conllu")

    if not os.path.exists(chunks_dir):
        print(f"Error: Chunks directory {chunks_dir} does not exist.")
        sys.exit(1)

    # Ensure output directory exists
    os.makedirs(output_dir, exist_ok=True)

    # Find all .conllu files in the chunks directory
    conllu_pattern = os.path.join(chunks_dir, "*.conllu")
    files = glob.glob(conllu_pattern)
    
    # Filter out the combined files and any generated reverted/simplified files
    files = [
        f for f in files 
        if os.path.basename(f) not in [
            "intercorp_combined.conllu",
            "intercorp_combined_reverted.conllu",
            "intercorp_combined_simplified.conllu"
        ] and not f.endswith("_reverted.conllu")
        and not f.endswith("_simplified.conllu")
        and not f.endswith("_reverted.zh-00.conllu")
        and not f.endswith("_simplified.zh-00.conllu")
    ]
    
    if not files:
        print("Error: No processed CoNLL-U files found to merge.")
        sys.exit(1)

    # Sort files to ensure stable, reproducible order
    files.sort()

    print(f"Found {len(files)} individual CoNLL-U files to merge.")
    print(f"Merging into {output_file}...")

    total_bytes = 0
    merged_count = 0

    with open(output_file, "wb") as outfile:
        for fpath in files:
            fname = os.path.basename(fpath)
            size_mb = os.path.getsize(fpath) / (1024 * 1024)
            print(f"  Merging {fname} ({size_mb:.2f} MB)...")
            
            # Stream read/write in blocks of 64KB
            try:
                with open(fpath, "rb") as infile:
                    while True:
                        block = infile.read(65536)
                        if not block:
                            break
                        outfile.write(block)
                        total_bytes += len(block)
                
                # Ensure each file's content ends with a newline to separate neatly
                outfile.write(b"\n")
                merged_count += 1
            except Exception as e:
                print(f"Error merging {fname}: {e}")

    final_mb = total_bytes / (1024 * 1024)
    print("-" * 50)
    print(f"Done! Successfully merged {merged_count} files into {output_file} ({final_mb:.2f} MB).")

if __name__ == "__main__":
    main()
