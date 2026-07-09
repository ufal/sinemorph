#!/usr/bin/env python3

import sys
import json
import re

def try_to_merge(entries,merged_attrname):
    values = {}
    for entry in entries:
        for attrname in entry['json_short']:
            if attrname.endswith(merged_attrname):
                value = entry['json_short'][attrname]

                # normalize POS lists, because of e.g. ADV:89 | ADJ:27 
                if merged_attrname == 'pos': # 
                    pos_list = sorted([re.sub(r":\d+", "", x) for x in value.split(" | ")])
                    value = " | ".join(pos_list)

                if value: # empty strings not counted
                    values[value] = 1


    if len(values) == 0:
        return("none")
    elif len(values) == 1:
        return("unique")
    else:
        return("different")

headword = ""
short_signature = ""
long_signature = ""
entries = []


for line in sys.stdin:
    line = line.rstrip()
    if line != "":
        print(line)
    columns = line.split('\t')

    linetype = columns[0]

    if linetype == "" and entries: # flush merge attempt reports
        
        for merged_attr in ['pos','pinyin','traditional']:
            print("\t".join(
                ["MERGE_ATTEMPT_"+merged_attr.upper(),
                 headword,
                 try_to_merge(entries,merged_attr),
                 ]))

        headword = ""
        short_signature = ""
        long_signature = ""
        entries = []
        print()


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
