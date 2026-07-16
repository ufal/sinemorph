#!/usr/bin/env python3

import re
import sys
import json
from collections import Counter

def report(msg):
    print(msg, file=sys.stderr)


import unicodedata

def is_han_char(c):
    return 'CJK UNIFIED IDEOGRAPH' in unicodedata.name(c, '')

def is_chinese_only(text):
    return all(is_han_char(c) for c in text)

# -------- pinyin conversion using Unicode decomposition and tone numbers

import unicodedata

_TONE_MAP = {
    '\u0304': '1',  # COMBINING MACRON   → tone 1
    '\u0301': '2',  # COMBINING ACUTE ACCENT → tone 2
    '\u030C': '3',  # COMBINING CARON    → tone 3
    '\u0300': '4',  # COMBINING GRAVE ACCENT → tone 4
}

def _tone_number(ch: str) -> str | None:
    """Return tone number for a combining mark, or None."""
    return _TONE_MAP.get(ch)

def pinyin_to_canonical(pinyin: str) -> str:
    """
    Convert a pinyin string to a tone‑neutral, space‑independent canonical form:
    1. NFD decompose.
    2. Replace tone marks with numbers 1‑4.
    3. If a syllable has no tone, add a neutral tone (0).
    4. Remove spaces.
    5. Move all numbers to the end while preserving their original order.
    """
    letters: list[str] = []
    numbers: list[str] = []

    for syllable in pinyin.split():
        # Decompose to separate base letters from combining marks
        decomposed = unicodedata.normalize('NFD', syllable)
        has_tone = False

        for ch in decomposed:
            if ch == ' ':
                continue
            if ch.isdigit():
                numbers.append(ch)
                has_tone = True
            elif (tone := _tone_number(ch)) is not None:
                numbers.append(tone)
                has_tone = True
            else:
                letters.append(ch)

        # No explicit tone → neutral tone (0) for this syllable
        if not has_tone:
            numbers.append('0')

    # Remove any stray spaces that might have gotten into letters (shouldn't happen)
    letters = [c for c in letters if c != ' ']
    return ''.join(letters + numbers)

def normalize_pinyin(pinyin: str) -> str:
    """
    Normalize a pinyin field possibly containing multiple pronunciations
    separated by ' | '. Each pronunciation is converted to its canonical
    form and duplicates are removed while preserving order.
    """
    if not pinyin:
        return ""
    pronunciations = [p.strip() for p in pinyin.split(" | ") if p.strip()]
    seen = set()
    result = []
    for pron in pronunciations:
        canon = pinyin_to_canonical(pron)
        if canon not in seen:
            seen.add(canon)
            result.append(canon)
    return " | ".join(result)

# --------------- end of pinyin part

def moedict_pos_ud_upos(tag):
    """Map coarse Japanese POS tags to approximate UD UPOS tags."""

    mapping = {
        "名": "NOUN",
        "動": "VERB",
        "形": "ADJ",
        "副": "ADV",
        "助": "PART",    # Could also be ADP or SCONJ depending on token.
        "擬": "ADV",      # Often ADV; sometimes NOUN or INTJ.
        "代": "PRON",
        "連": "DET",
        "歎": "INTJ",
        "介": "ADP",      # Approximation.
        "量": "NUM",
        "綴": "CCONJ",    # Could also be SCONJ.
    }

    return mapping.get(tag, tag) # leave the original if not present in the table


def wik_pos_to_ud_upos(tag):
    mapping = {
        "verb": "VERB",
        "character": "NOUN",      # depends on language; often treated as symbol/noun
        "name": "PROPN",
        "adj": "ADJ",
        #"phrase": "X",            # multi-word expression; no UPOS equivalent
        "adv": "ADV",
        #"proverb": "X",           # fixed expression; no UPOS equivalent
        "pron": "PRON",
        "intj": "INTJ",
        "conj": "CCONJ",          # could be SCONJ depending on function
        "classifier": "NOUN",     # often NOUN; sometimes NUM in Asian languages
        "num": "NUM",
        "prep": "ADP",
        "particle": "PART",
        "symbol": "SYM",
        "postp": "ADP",           # postpositions are ADP in UD
        "det": "DET",
        #"suffix": "X",            # morphology, not a syntactic POS
        "punct": "PUNCT",
        #"prefix": "X",            # morphology, not a syntactic POS
        #"romanization": "X",      # orthographic representation
        "circumpos": "ADP",       # circumpositions → ADP
        #"infix": "X",             # morphology, not a syntactic POS
    }

    return mapping.get(tag.lower(), tag.upper())



input_entries = {}
output_entries = {}


for resource in ['cedict','moedict','wiktionary','intercorp','leipzig']:
    filename = f'../data/interim/{resource}.tsv'
    report(f"Loading {filename}")
    fh = open(filename)

    first_line = fh.readline().rstrip()
    column_names = first_line.split("\t")
    column_names.pop(0) # always 'simplified'
    
    for line in fh:
        column_values = line.rstrip().split("\t")
        column_values.extend(["","",""])  # very dirty, but there were some short lines (too few tabs in moed)
        headword = column_values.pop(0)

        if not is_chinese_only(headword) or len(headword)>5:
            continue
        
        dict_short_attrs = {}  # for short structured values
        dict_long_attrs = {}   # for potentially longer pieces of text
        
        for i in range(len(column_names)):
            attr_name = column_names[i]

            if attr_name == "bopomofo": # Pavel said it's not useful
                continue

            if i >= len(column_values):
                report(f"LINE: {line}")
                report(len(column_names))
                report(len(column_values))

            attr_value = column_values[i]
        
            if attr_name == "pinyin":
                attr_value = normalize_pinyin(attr_value)

            if attr_name == "pos" and resource == "moedict":
                attr_value = " | ".join(moedict_pos_ud_upos(pos) for pos in attr_value.split(" | "))

            if attr_name == "pos" and resource == "wiktionary":
                attr_value = " | ".join(wik_pos_to_ud_upos(pos) for pos in attr_value.split(" | "))


            if attr_name in ['meaning_en','meaning_zh','synonyms','antonyms','tags']:
                dict_long_attrs[ resource[0:3] + "_" + attr_name ] = attr_value
            else:
                dict_short_attrs[ resource[0:3] + "_" + attr_name ] = attr_value

        if not headword in input_entries:
            input_entries[headword] = []

        signature = '__cilmw'
        signature = signature.replace(resource[0],resource[0].upper())

        entry = {
            'signature': signature,
            'short_json' : json.dumps(dict_short_attrs, ensure_ascii=False),
            'long_json' : json.dumps(dict_long_attrs, ensure_ascii=False)            
        }

        input_entries[headword].append(entry)

print("line_type\theadword\tsignature\tshort_json\tlong_json")

for headword in input_entries:
    print("")
    
    counts = Counter() # computing aggregated signature
    for entry in input_entries[headword]: 
        for resource_code in ['C','I','L','M','W']:
            if resource_code in entry['signature']:
                counts[resource_code] += 1
    union_signature = "__cilmw"
    signature_with_counts = "__cilmw"
    for resource_code in counts:
        union_signature = union_signature.replace(resource_code.lower(), resource_code)
        signature_with_counts = signature_with_counts.replace(resource_code.lower(),
                                                                resource_code+str(counts[resource_code]))

    print(f"HEADWORD_LINE\t{headword}\t{union_signature}\t{signature_with_counts}")

    for entry in input_entries[headword]:
        print("ORIG_ENTRY_LINE\t"+"\t".join([headword,entry['signature'],entry['short_json'],entry['long_json']]))
    
print() # one more line to ensure that there's an empty line after each headword group



 
