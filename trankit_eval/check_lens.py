import sys
import os

with open('test_p1.conllu', 'r', encoding='utf-8') as f:
    lines = f.read().strip().split('\n\n')

for sent in lines:
    sent_lines = sent.strip().split('\n')
    text = ""
    form_chars = ""
    for line in sent_lines:
        if line.startswith('# text = '):
            text = line[len('# text = '):].strip()
        elif '\t' in line:
            parts = line.split('\t')
            if '-' not in parts[0] and '.' not in parts[0]:
                form_chars += parts[1]
    
    text_nospace = text.replace(' ', '')
    if len(text_nospace) != len(form_chars):
        print(f"Length mismatch!\nText: {text}\nText no space len: {len(text_nospace)}\nForm chars: {form_chars}\nForm len: {len(form_chars)}\n")
