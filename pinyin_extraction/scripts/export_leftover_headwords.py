import pandas as pd
from collections import Counter, defaultdict

df_moe = pd.read_csv('pinyin_extraction/output/sinemorph_0.5_moedict.tsv', sep='\t', dtype=str, keep_default_na=False)
df_final = pd.read_csv('pinyin_extraction/output/sinemorph_0.6_final.tsv', sep='\t', dtype=str, keep_default_na=False)

# Leftover headwords are those where pronunc was empty in sinemorph_0.5_moedict.tsv
uncovered_mask = df_moe['pronunc'] == ''
uncovered_df = df_moe[uncovered_mask].copy()

# Add fallback pronunciation from sinemorph_0.6_final.tsv
uncovered_df['fallback_pronunc'] = df_final.loc[uncovered_mask, 'pronunc'].values
uncovered_df['char_length'] = uncovered_df['headword'].apply(len)

# Load resource signature
df_sig = pd.read_csv('data/interim/unified_lemmas_simp_only_signature.tsv', sep='\t', usecols=['simplified', 'resource_signature'], dtype=str, keep_default_na=False)
simp_to_sigs = defaultdict(set)
for s, sig in zip(df_sig['simplified'], df_sig['resource_signature']):
    simp_to_sigs[s].add(sig)

origin_list = []
sig_list = []
for hw in uncovered_df['headword']:
    if hw in simp_to_sigs:
        sigs = simp_to_sigs[hw]
        has_C = any('C' in sig for sig in sigs)
        has_M = any('M' in sig for sig in sigs)
        has_W = any('W' in sig for sig in sigs)
        has_I = any('I' in sig for sig in sigs)
        has_L = any('L' in sig for sig in sigs)
        sig = ('C' if has_C else 'c') + ('I' if has_I else 'i') + ('L' if has_L else 'l') + ('M' if has_M else 'm') + ('W' if has_W else 'w')
        sig_list.append(sig)
        
        has_dict = has_C or has_M or has_W
        has_corp = has_I or has_L
        if has_corp and not has_dict:
            origin_list.append('Corpora Only (Intercorp/Leipzig)')
        elif has_W and not (has_C or has_M):
            if has_corp:
                origin_list.append('Wiktionary + Corpora')
            else:
                origin_list.append('Wiktionary Only')
        elif has_M and not has_C:
            origin_list.append('Moedict (Special/Non-standard tone)')
        else:
            origin_list.append(f'Other ({sig})')
    else:
        sig_list.append('cilmw')
        origin_list.append('Corpora Only (Sub-threshold)')

uncovered_df['resource_signature'] = sig_list
uncovered_df['source_origin'] = origin_list

# Save to output file
out_tsv = 'pinyin_extraction/output/residual_uncovered_headwords.tsv'
uncovered_df[['headword', 'char_length', 'freq_ppm', 'main_pos', 'pos_distrib', 'resource_signature', 'source_origin', 'fallback_pronunc']].to_csv(out_tsv, sep='\t', index=False)

# Save headwords only (plain text list)
out_txt = 'pinyin_extraction/output/residual_uncovered_headwords.txt'
with open(out_txt, 'w', encoding='utf-8') as f:
    for hw in uncovered_df['headword']:
        f.write(hw + '\n')

print(f'Total leftover headwords: {len(uncovered_df)}')
print(f'Saved full TSV to: {out_tsv}')
print(f'Saved plain text list to: {out_txt}')

print('\nLength breakdown:')
print(uncovered_df['char_length'].value_counts().sort_index())

print('\nOrigin breakdown:')
print(uncovered_df['source_origin'].value_counts())
