"""
Concatenates all processed CoNLL-U files in data/chunks/ into a single unified intercorp_combined.conllu file.
"""

import os
import glob

def main():
    chunks_dir = "data/chunks"
    output_file = os.path.join(chunks_dir, "intercorp_combined.conllu")
    
    if not os.path.exists(chunks_dir):
        print(f"Error: Chunks directory {chunks_dir} does not exist.")
        return

    # Find all .conllu files in the directory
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
        print("No processed CoNLL-U files found in data/chunks/ to merge.")
        return

    # Sort files to ensure stable, reproducible order
    files.sort()

    print(f"Found {len(files)} individual CoNLL-U files to merge.")
    print(f"Merging into {output_file}...")

    total_bytes = 0
    merged_count = 0

    with open(output_file, "w", encoding="utf-8") as outfile:
        for fpath in files:
            fname = os.path.basename(fpath)
            size_mb = os.path.getsize(fpath) / (1024 * 1024)
            print(f"  Merging {fname} ({size_mb:.2f} MB)...")
            
            try:
                with open(fpath, "r", encoding="utf-8") as infile:
                    # Stream read/write in blocks of 64KB
                    while True:
                        block = infile.read(65536)
                        if not block:
                            break
                        outfile.write(block)
                        total_bytes += len(block.encode("utf-8"))
                
                # Add a trailing newline to separate files cleanly
                outfile.write("\n")
                merged_count += 1
            except Exception as e:
                print(f"Error merging {fname}: {e}")

    final_mb = total_bytes / (1024 * 1024)
    print("-" * 50)
    print(f"Done! Successfully merged {merged_count} files into {output_file} ({final_mb:.2f} MB).")

if __name__ == "__main__":
    main()
