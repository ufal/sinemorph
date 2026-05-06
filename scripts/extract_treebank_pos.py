"""
Extracts and normalizes POS lists from the Chinese Treebank (CTB) and GSD treebanks.
"""

import os
import datasets

def main():
    out_file = 'data/processed/treebank_pos_list.tsv'
    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    
    unique_entries = set()

    # 1. CTB 8 from huggingface
    print("Processing CTB 8...")
    ds_dict = datasets.load_dataset('AlienKevin/ctb8')
    tag_names = ds_dict['train'].features['pos_tags_ctb'].feature.names
    
    for split in ds_dict.keys():
        for item in ds_dict[split]:
            tokens = item['tokens']
            tags = item['pos_tags_ctb']
            for t, tag_idx in zip(tokens, tags):
                # some words might be empty?
                if t:
                    tag_str = tag_names[tag_idx]
                    unique_entries.add((t, tag_str, 'ctb8'))

    # 2. GSD from conllu
    print("Processing GSD...")
    gsd_dir = 'data/raw/ud_chinese_gsd'
    for split in ['train', 'dev', 'test']:
        filepath = os.path.join(gsd_dir, f'zh_gsd-ud-{split}.conllu')
        if not os.path.exists(filepath):
            continue
        with open(filepath, 'r', encoding='utf-8') as f:
            for line in f:
                if line.startswith('#') or not line.strip():
                    continue
                parts = line.strip().split('\t')
                if len(parts) > 4:
                    word = parts[1]
                    upos = parts[3]
                    xpos = parts[4]
                    if word:
                        if upos != '_':
                            unique_entries.add((word, upos, 'gsd_upos'))
                        if xpos != '_':
                            unique_entries.add((word, xpos, 'gsd_xpos'))

    # Write out
    print(f"Writing to {out_file}...")
    with open(out_file, 'w', encoding='utf-8') as f:
        f.write("word\tpos\tcorpus\n")
        for word, pos, corpus in sorted(list(unique_entries)):
            f.write(f"{word}\t{pos}\t{corpus}\n")
    print("Done!")

if __name__ == '__main__':
    main()
