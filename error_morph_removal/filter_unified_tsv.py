import csv
import os
import shutil

_here = os.path.dirname(os.path.abspath(__file__))
_root = os.path.dirname(_here)

unified_tsv = os.path.join(_root, 'input_lemmasets', 'unified_lemmas.tsv')
temp_tsv = os.path.join(_root, 'input_lemmasets', 'unified_lemmas.tmp.tsv')

def main():
    filter_file = os.path.join(_here, 'filter_morphs.txt')
    if not os.path.exists(filter_file):
        filter_file = os.path.join(_here, 'filter morphs.txt')
        if not os.path.exists(filter_file):
            print("Filter morphs list not found.")
            return

    with open(filter_file, 'r', encoding='utf-8') as f:
        filter_morphs = {line.strip() for line in f if line.strip()}

    print(f"Loaded {len(filter_morphs)} characters to filter.")

    if not os.path.exists(unified_tsv):
        print(f"{unified_tsv} not found.")
        return

    removed_error_morphs = 0
    removed_phrases = 0
    removed_used_in = 0
    total_count = 0

    with open(unified_tsv, 'r', encoding='utf-8') as fin, \
         open(temp_tsv, 'w', encoding='utf-8', newline='') as fout:
        
        reader = csv.reader(fin, delimiter='\t')
        writer = csv.writer(fout, delimiter='\t')
        
        headers = next(reader, None)
        meaning_en_idx = -1
        if headers:
            writer.writerow(headers)
            try:
                meaning_en_idx = headers.index('meaning_en')
            except ValueError:
                pass
            
        for row in reader:
            if not row:
                continue
            total_count += 1
            trad = row[0]
            if trad in filter_morphs:
                removed_error_morphs += 1
                continue
            if len(trad) > 3:
                removed_phrases += 1
                continue
            if meaning_en_idx != -1 and meaning_en_idx < len(row) and 'used in' in row[meaning_en_idx].lower():
                removed_used_in += 1
                continue
            writer.writerow(row)

    shutil.move(temp_tsv, unified_tsv)
    print(f"Processed {total_count} rows.")
    print(f"Removed {removed_error_morphs} single-character error morph rows.")
    print(f"Removed {removed_phrases} phrase rows (>3 characters).")
    print(f"Removed {removed_used_in} rows with 'used in' in english definition.")
    print(f"Updated {unified_tsv}.")

if __name__ == "__main__":
    main()
