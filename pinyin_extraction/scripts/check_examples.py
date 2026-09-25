import csv
import re
from typing import Dict, List, Tuple

def main():
    untagged = []
    with open(r'e:/sinemorph/pinyin_extraction/output/sinemorph_0.6_final.tsv', 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            if not row['main_pos'].strip():
                untagged.append(row['headword'].strip())

    print(f"Total untagged headwords: {len(untagged):,}")

    moe_defs = {}
    with open(r'e:/sinemorph/data/interim/moedict.tsv', 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            s = row.get('simplified', '').strip()
            t = row.get('traditional', '').strip()
            m = row.get('meaning_zh', '').strip()
            if s and s not in moe_defs:
                moe_defs[s] = m
            if t and t not in moe_defs:
                moe_defs[t] = m

    has_ru = 0
    has_book = 0
    sample_examples = []

    ru_pat = re.compile(r'如[：:]\s*[「“]([^」”]+)[」”]|如[「“]([^」”]+)[」”]')
    # Matches classical citations like 《...》...：「...」 or 〈...〉...：「...」
    book_pat = re.compile(r'[《〈][^》〉]+[》〉][^「“\n]{0,50}[：:]\s*[「“]([^」”]+)[」”]')

    for hw in untagged:
        d = moe_defs.get(hw, '')
        m_ru = ru_pat.findall(d)
        m_book = book_pat.findall(d)

        if m_ru:
            has_ru += 1
            ex = m_ru[0][0] or m_ru[0][1]
            if len(sample_examples) < 10:
                sample_examples.append((hw, 'modern_ru', ex))
        elif m_book:
            has_book += 1
            if len(sample_examples) < 20:
                sample_examples.append((hw, 'classical_book', m_book[0]))

    total_ex = has_ru + has_book
    print(f"Modern usage examples (如：「...」):       {has_ru:,} ({has_ru/len(untagged)*100:.1f}%)")
    print(f"Classical citation quotes (《...》「...」): {has_book:,} ({has_book/len(untagged)*100:.1f}%)")
    print(f"Total entries with extracted examples:     {total_ex:,} ({total_ex/len(untagged)*100:.1f}%)")

    print("\nSample extracted sentence examples:")
    for hw, kind, ex in sample_examples:
        print(f"  [{kind:14}] {hw:10}: {ex}")

if __name__ == '__main__':
    main()
