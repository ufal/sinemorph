#!/usr/bin/env python3
import pandas as pd
import argparse
import os

def main():
    parser = argparse.ArgumentParser(description="Calculate pairwise coverage of resources.")
    parser.add_argument("--input", required=True, help="Input TSV file with resource_signature column")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: {args.input} not found. Please run 'make build-unified' first.")
        return

    print(f"Loading data from {args.input}...")
    # We only need to load the signature column to save memory
    df = pd.read_csv(args.input, sep='\t', usecols=['resource_signature'], dtype=str)
    
    sources = [
        ('CEDICT', 'C'),
        ('Moedict', 'M'),
        ('Wiktionary', 'W'),
        ('InterCorp', 'I'),
        ('Leipzig', 'L')
    ]
    
    # Create boolean masks for presence of each source
    for name, char in sources:
        df[name] = df['resource_signature'].apply(lambda x: char in x if isinstance(x, str) else False)
        
    print("\nPairwise Coverage Matrix (Percentage):")
    print("Read as: 'Given that a lemma exists in [ROW], what percentage is covered by [COLUMN]?'\n")
    
    # Print Markdown table header
    header = "| Given \\ Covered By | " + " | ".join([s[0] for s in sources]) + " |"
    print(header)
    print("| :--- | " + " | ".join([":---:" for _ in sources]) + " |")
    
    for row_name, _ in sources:
        row_str = f"| **{row_name}** |"
        # Filter dataframe to only rows where the 'row' source is present
        row_data = df[df[row_name] == True]
        total = len(row_data)
        
        if total == 0:
            row_str += " " + " | ".join(["0.0%" for _ in sources]) + " |"
            print(row_str)
            continue
            
        for col_name, _ in sources:
            if row_name == col_name:
                row_str += f" 100.0% ({total:,}) |"
            else:
                overlap = len(row_data[row_data[col_name] == True])
                pct = (overlap / total) * 100
                row_str += f" {pct:.1f}% |"
                
        print(row_str)

if __name__ == "__main__":
    main()
