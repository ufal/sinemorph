import os
import sys
import re
import csv
import pandas as pd
from collections import Counter
from opencc import OpenCC

# Increase CSV limits
maxInt = sys.maxsize
while True:
    try:
        csv.field_size_limit(maxInt)
        break
    except OverflowError:
        maxInt = int(maxInt / 10)

dataset_path = 'sinemorph-0.6.tsv' if os.path.exists('sinemorph-0.6.tsv') else 'pinyin_extraction/output/sinemorph_0.6_final.tsv'
df = pd.read_csv(dataset_path, sep='\t', dtype=str, keep_default_na=False)

print(f"Total Rows / Entries:      {len(df):,}")
print(f"Unique Headwords:          {df['headword'].nunique():,}")
print(f"Empty Pinyin Rows:         {(df['pronunc'].str.strip() == '').sum()}")

# 1. Source Provenance
t2s = OpenCC('t2s')
ced_keys = set()
cedict_path = 'data/raw/cedict/cedict_ts.u8'
if os.path.exists(cedict_path):
    with open(cedict_path, 'r', encoding='utf-8') as f:
        for line in f:
            if line.startswith('#'):
                continue
            m = re.match(r'^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/', line)
            if m:
                trad, simp, _, _ = m.groups()
                ced_keys.add(simp)
                ced_keys.add(t2s.convert(simp))
                ced_keys.add(trad)
                ced_keys.add(t2s.convert(trad))

moe_keys = set()
moedict_path = 'data/interim/moedict.tsv'
if os.path.exists(moedict_path):
    with open(moedict_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            simp = row.get('simplified', '').strip()
            trad = row.get('traditional', '').strip()
            if simp:
                moe_keys.add(simp)
                moe_keys.add(t2s.convert(simp))
            if trad:
                moe_keys.add(trad)
                moe_keys.add(t2s.convert(trad))

both_cnt = 0
ced_only_cnt = 0
moe_only_cnt = 0
llm_cnt = 0

for hw in df['headword']:
    in_ced = hw in ced_keys
    in_moe = hw in moe_keys
    if in_ced and in_moe:
        both_cnt += 1
    elif in_ced:
        ced_only_cnt += 1
    elif in_moe:
        moe_only_cnt += 1
    else:
        llm_cnt += 1

print("\n--- 1. Provenance Breakdown ---")
print(f"CEDICT only:               {ced_only_cnt:,} ({ced_only_cnt/len(df)*100:.2f}%)")
print(f"MOEDICT only:              {moe_only_cnt:,} ({moe_only_cnt/len(df)*100:.2f}%)")
print(f"Both Dictionaries (Union): {both_cnt:,} ({both_cnt/len(df)*100:.2f}%)")
print(f"Curated LLM Residual:      {llm_cnt:,} ({llm_cnt/len(df)*100:.2f}%)")

# 2. Length Distribution
len_counts = Counter(df['headword'].apply(len))
print("\n--- 2. Headword Length Distribution ---")
for l in sorted(len_counts.keys()):
    c = len_counts[l]
    print(f"  {l}-character:              {c:,} ({c/len(df)*100:.2f}%)")

# Average length
avg_len = df['headword'].apply(len).mean()
print(f"  Average length:          {avg_len:.2f} characters")

# 3. POS Distribution
pos_counts = Counter(df['main_pos'])
print("\n--- 3. Main Part-of-Speech Distribution ---")
for pos, c in pos_counts.most_common(12):
    print(f"  {pos:<8}:                 {c:,} ({c/len(df)*100:.2f}%)")

# Single vs Multi POS
multi_pos = df['pos_distrib'].apply(lambda d: '|' in d or len(d.split()) > 1).sum()
single_pos = len(df) - multi_pos
print(f"  Single-POS:              {single_pos:,} ({single_pos/len(df)*100:.2f}%)")
print(f"  Multi-POS:               {multi_pos:,} ({multi_pos/len(df)*100:.2f}%)")

# 4. Phonological / Pronunciation Statistics
readings_per_hw = df['pronunc'].apply(lambda p: len(p.split(' / ')))
print("\n--- 4. Pronunciation & Polyphony Statistics ---")
single_readings = (readings_per_hw == 1).sum()
multi_readings = (readings_per_hw > 1).sum()
print(f"  Single reading:          {single_readings:,} ({single_readings/len(df)*100:.2f}%)")
print(f"  Polyphonic (multi-pinyin):{multi_readings:,} ({multi_readings/len(df)*100:.2f}%)")
print(f"  Max readings per word:   {readings_per_hw.max()}")

top_polyphonic = df.assign(num_r=readings_per_hw).sort_values(by='num_r', ascending=False).head(5)
print("\n  Top Polyphonic Entries:")
for _, r in top_polyphonic.iterrows():
    print(f"    - {r['headword']} ({r['num_r']} readings): {r['pronunc']}")

# Tone distribution across syllables
tone_counts = Counter()
total_syllables = 0
erization_cnt = 0
cap_cnt = 0
bracket_cnt = 0
u_colon_cnt = 0

for hw, pron in zip(df['headword'], df['pronunc']):
    if '[' in pron:
        bracket_cnt += 1
    if any(c.isupper() for c in pron):
        cap_cnt += 1
    if 'u:' in pron:
        u_colon_cnt += 1
    if any(tok == 'r5' for tok in pron.split()):
        erization_cnt += 1
        
    for rd in pron.split(' / '):
        for syl in rd.strip().split():
            total_syllables += 1
            if syl.endswith(('1','2','3','4','5')):
                tone_counts[syl[-1]] += 1
            elif re.search(r'([1-5])', syl):
                m = re.findall(r'([1-5])', syl)
                for t in m:
                    tone_counts[t] += 1
            else:
                tone_counts['bracket/other'] += 1

print("\n--- 5. Syllable & Tone Distribution ---")
print(f"  Total syllable instances: {total_syllables:,}")
tone_labels = {
    '1': 'Tone 1 (Flat / 阴平)',
    '2': 'Tone 2 (Rising / 阳平)',
    '3': 'Tone 3 (Dipping / 上声)',
    '4': 'Tone 4 (Falling / 去声)',
    '5': 'Tone 5 (Neutral / 轻声)',
    'bracket/other': 'Bracketed/Non-numbered'
}
total_tones = sum(tone_counts.values())
for t in ['1', '2', '3', '4', '5', 'bracket/other']:
    if t in tone_counts:
        c = tone_counts[t]
        lbl = tone_labels.get(t, t)
        print(f"  {lbl:<24}: {c:,} ({c/total_tones*100:.2f}%)")

print("\n--- 6. Special Conventions & Features ---")
print(f"  Erized headwords (r5):   {erization_cnt:,} ({erization_cnt/len(df)*100:.2f}%)")
print(f"  Capitalized (PROPN etc): {cap_cnt:,} ({cap_cnt/len(df)*100:.2f}%)")
print(f"  Entries with 'u:' (ü):   {u_colon_cnt:,} ({u_colon_cnt/len(df)*100:.2f}%)")
print(f"  Bracketed entries:       {bracket_cnt:,} ({bracket_cnt/len(df)*100:.2f}%)")

# Frequency Stats
df['freq_num'] = pd.to_numeric(df['freq_ppm'], errors='coerce').fillna(0)
print("\n--- 7. Frequency (PPM) Distribution ---")
print(f"  Max freq (PPM):          {df['freq_num'].max():.2f} (Headword: {df.loc[df['freq_num'].idxmax(), 'headword']})")
print(f"  Median freq (PPM):       {df['freq_num'].median():.2f}")
print(f"  Mean freq (PPM):         {df['freq_num'].mean():.2f}")
print(f"  Zero freq count:         {(df['freq_num'] == 0).sum():,} ({(df['freq_num'] == 0).sum()/len(df)*100:.2f}%)")
