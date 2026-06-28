import csv
import sys
import opencc

def main():
    input_file = "data/interim/unified_lemmas.tsv"
    output_file = "data/interim/traditional_leakage.tsv"

    converter = opencc.OpenCC('t2s')
    
    source_counts = {
        "CEDICT": 0,
        "Moedict": 0,
        "Wiktionary": 0,
        "Intercorp": 0,
        "Leipzig": 0
    }
    
    total_leaks = 0
    total_rows = 0
    
    print(f"Reading {input_file}...")
    
    leaked_rows = []
    
    with open(input_file, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            total_rows += 1
            simp_key = row["simplified"]
            
            # Use OpenCC to get what it SHOULD be
            converted = converter.convert(simp_key)
            
            if converted != simp_key:
                total_leaks += 1
                
                # Check which sources contributed this row
                sources = []
                if row.get("cedict_meaning_en"):
                    source_counts["CEDICT"] += 1
                    sources.append("CEDICT")
                if row.get("moedict_meaning_zh"):
                    source_counts["Moedict"] += 1
                    sources.append("Moedict")
                if row.get("wiktionary_pinyin") or row.get("wiktionary_meaning_en") or row.get("wiktionary_meaning_zh"):
                    source_counts["Wiktionary"] += 1
                    sources.append("Wiktionary")
                if row.get("intercorp_freq"):
                    source_counts["Intercorp"] += 1
                    sources.append("Intercorp")
                if row.get("leipzig_freq"):
                    source_counts["Leipzig"] += 1
                    sources.append("Leipzig")
                    
                leaked_rows.append({
                    "original_key": simp_key,
                    "should_be": converted,
                    "sources": ",".join(sources)
                })

    print("-" * 40)
    print(f"Scanned {total_rows:,} total rows.")
    print(f"Found {total_leaks:,} rows with un-simplified characters.")
    print("\nLeakage by source:")
    for source, count in sorted(source_counts.items(), key=lambda x: x[1], reverse=True):
        print(f"  {source}: {count:,}")
        
    print(f"\nWriting diagnostic list to {output_file}...")
    with open(output_file, "w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=["original_key", "should_be", "sources"], delimiter="\t")
        writer.writeheader()
        writer.writerows(leaked_rows)
        
    print("Done.")

if __name__ == "__main__":
    main()
