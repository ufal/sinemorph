import csv
import os
import shutil

unified_tsv = r"E:\sinemorph\input_lemmasets\unified_lemmas.tsv"
filter_file = r"E:\sinemorph\error_morph_removal\filter morphs.txt"
temp_tsv = r"E:\sinemorph\input_lemmasets\unified_lemmas.tmp.tsv"

def main():
    filter_file = r"E:\sinemorph\error_morph_removal\filter morphs.txt"
    if not os.path.exists(filter_file):
        filter_file = r"E:\sinemorph\error_morph_removal\filter morphs"
        if not os.path.exists(filter_file):
            print("Filter morphs list not found.")
            return

    with open(filter_file, 'r', encoding='utf-8') as f:
        filter_morphs = {line.strip() for line in f if line.strip()}

    print(f"Loaded {len(filter_morphs)} characters to filter.")

    if not os.path.exists(unified_tsv):
        print(f"{unified_tsv} not found.")
        return

    removed_count = 0
    total_count = 0

    with open(unified_tsv, 'r', encoding='utf-8') as fin, \
         open(temp_tsv, 'w', encoding='utf-8', newline='') as fout:
        
        reader = csv.reader(fin, delimiter='\t')
        writer = csv.writer(fout, delimiter='\t')
        
        headers = next(reader, None)
        if headers:
            writer.writerow(headers)
            
        for row in reader:
            if not row:
                continue
            total_count += 1
            trad = row[0]
            if len(trad) == 1 and trad in filter_morphs:
                removed_count += 1
                continue
            writer.writerow(row)

    shutil.move(temp_tsv, unified_tsv)
    print(f"Processed {total_count} rows. Removed {removed_count} single-character error morph rows.")
    print(f"Updated {unified_tsv}.")

if __name__ == "__main__":
    main()
