#!/usr/bin/env python3

import sys
import json
import re


def accept_headword(headword, short_signature, long_signature, entries):

    # "vyhodit všechno, co je jenom v moedictu a současně je to literární citace (divné závorky)"
    if short_signature == "__cilMw" and re.search(r"《.*》|〈.*〉",entries[0]['json_long']['moe_meaning_zh']):
            return False
    # Ubylo 47k řádků: 336096-288680  = 47416


    # "kandidát na vyhození: když je něco jenom v korpusech a jenom PROPN"
    if short_signature == "__cIlmw" and re.search(r"^PROPN:\d+$",entries[0]['json_short']['int_pos']):
            return False
    if short_signature == "__ciLmw" and re.search(r"^PROPN:\d+$",entries[0]['json_short']['lei_pos']):
            return False
    # pokles na 271263
    
    # "vyhodit všechno, protože to je jenom ve wiktionary (jsou tam jak jednotlivé znaky, tak delší fráze)""
    if short_signature == "__cilmW":
            return False
    # pokles na 197008

    # "1znakové a z MOE, pryč" (interpretuju jako jednoznakové jenom v MOE)
    if short_signature == "__cilMw" and len(headword) == 1:
            return False
    # pokles na 196601

    # "zahodit cokoliv s “transliteration” v glose"
    for entry in entries:
          if (entry['signature'] == "__cilmW" and 
            'transliteration' in entry['json_long']['wik_meaning_zh']):
                return False
    # pokles na 195756          

    # "Cedict , pokud má v pinyinu první slovo v versálce, tak je to PROPN. PRYČ!"
    for entry in entries:
        if entry['signature'] == "__Cilmw" and re.search(r"^[A-Z]",entry['json_short']['ced_pinyin']):
            return False
    # pokles na 177038

    # "idiom - vyhodit podle informace z Cedictu, nezbaví nás to všech"
    for entry in entries:
         if entry['signature'] == "__Cilmw" and "(idiom)" in entry['json_long']['ced_meaning_en']:
              return False
    # pokles na 171875

    # Filter out syntactic phrases ending with question particle 吗 / 嗎 (e.g. 不是吗, 不香吗, 约吗)
    if len(headword) > 1 and (headword.endswith("吗") or headword.endswith("嗎")) and headword not in ("干吗", "幹嗎"):
        return False

    return True



headword = ""
short_signature = ""
long_signature = ""
entries = []

first_line = True

current_headword_buffer = ""

for line in sys.stdin:
    line = line.rstrip()

    if first_line: # header line
        print(line)
        first_line = False
        continue

    
    columns = line.split('\t')

    linetype = columns[0]

    if linetype != "":
        current_headword_buffer += line + "\n"

    if linetype == "" and entries: # flush merge attempt reports
        
        if accept_headword(headword,short_signature,long_signature,entries):
            print(current_headword_buffer)

        current_headword_buffer = ""
        headword = ""
        short_signature = ""
        long_signature = ""
        entries = []


    elif linetype == "HEADWORD_LINE":
        headword = columns[1]
        short_signature = columns[2]
        long_signature = columns[3]

    elif linetype == "ORIG_ENTRY_LINE":
        entries.append({
            "signature" : columns[2],
            "json_short" : json.loads(columns[3]),
            "json_long" : json.loads(columns[4]),
        })
