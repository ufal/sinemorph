import csv
import sys

def verify_word(target):
    with open('data/interim/unified_lemmas.tsv', 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        rows = [row for row in reader if row['traditional'] == target]
        print(f"\n--- Results for {target} ({len(rows)} entries) ---")
        for i, row in enumerate(rows):
            print(f"Row {i+1}:")
            print(f"  CEDICT Pinyin: {row.get('cedict_pinyin', '')}")
            print(f"  MOEDICT Pinyin: {row.get('moedict_pinyin', '')}")
            print(f"  Meaning sample: {row.get('cedict_meaning_en', '')[:50]}")
            print(f"  Intercorp freq: {row.get('intercorp_count', '')}")

if __name__ == "__main__":
    verify_word("長")
    verify_word("丁")
    verify_word("乾")
