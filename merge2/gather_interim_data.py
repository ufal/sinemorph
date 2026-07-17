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

# -------- pinyin conversion from numbered to accented vowels, I did not find a library for that

sup_map = str.maketrans({
    "¹": "1",
    "²": "2",
    "³": "3",
    "⁴": "4",
    "⁵": "5",
})

tone_map = {
    "a": "aāáǎà",
    "e": "eēéěè",
    "i": "iīíǐì",
    "o": "oōóǒò",
    "u": "uūúǔù",
    "ü": "üǖǘǚǜ",
}

def accented_to_numbered_syllable(syllable):
    tone = 0
    #syllable = syllable.lower()  # casing needed because it represents something in CEDICT

    # najdi tón a nahradíme ho základním písmenem
    for base, accented in tone_map.items():
        for i, ch in enumerate(accented):
            if ch in syllable:
                tone = i
                syllable = syllable.replace(ch, base)
                break

    return syllable + (str(tone) if tone else "")


def accented_to_numbered(text):
    return " ".join(accented_to_numbered_syllable(s) for s in text.split())


def normalize_pinyin(input_pinyin):
   
    pinyin = input_pinyin

    # step 1: remove parenthesis
    pinyin = re.sub(r"[\[\]]", "", pinyin)
    pinyin = re.sub(r" \(.+?\)", "", pinyin)

    # step 2: replace upper script by numbers
    pinyin = pinyin.translate(sup_map)

    # step 3: replace numbers by vowel accents
    pinyin = accented_to_numbered(pinyin)
    
    # step 4: add spaces between adjacent syllables, e.g. in yi1yi1
    pinyin = re.sub(r'([1-5])(?=[a-zü])', r'\1 ', pinyin)
    
    # step 5: remove repeated identical pronunciations
    pinyin = " | ".join(set(pinyin.split(" | ")))

    #print (f"PPP\t{input_pinyin}\t{pinyin}")

    return pinyin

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



 
