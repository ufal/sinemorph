import opencc
import os

t2s = opencc.OpenCC('t2s')

data_dir = 'data'
trad_files = [os.path.join(data_dir, f) for f in os.listdir(data_dir) if f.startswith('zh_gsd-ud-test')]

mismatch_count = 0
for filepath in trad_files:
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            if line.startswith('# text = '):
                s = line[len('# text = '):].strip()
                s_simp = t2s.convert(s)
                if len(s) != len(s_simp):
                    mismatch_count += 1
                    print(f"Len diff: {len(s)} vs {len(s_simp)} -> {s} \n{s_simp}")

print(f"Total length mismatches: {mismatch_count}")
