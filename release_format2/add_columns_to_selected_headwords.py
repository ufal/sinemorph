#!/usr/bin/env python3

import sys
import json
import re

total_corpus_size = 70199431+22670642  # number of words in intercorp + leipzig

headwords_dict = {}
headwords_list = []
headword2features = {}

# first, read headwords which we are interested in
for line in sys.stdin:
    headword= line.rstrip().split("\t")[0]
    headwords_dict[headword] = len(headwords_list)
    headwords_list.append(headword)

# second, read all info from the huge textual file and add features from it

fh = open("../merge2/filtered_report.tsv")

headword = ""
short_signature = ""
long_signature = ""
entries = []

for line in fh:
    columns = line.rstrip().split("\t")

    linetype = columns[0]

    if linetype == "" and entries: # flush merge attempt reports

        if headword in headwords_dict:
            
            # now the important part: extraction of features from entries
            features = {}

            # pronunciation
            pinyin = ""
            for resource in ['ced','moe','wik']:  # estimated order of reliability
                for entry in entries:
                    attr_name = f"{resource}_pinyin"
                    if attr_name in entry['json_short'] and entry['json_short'][attr_name] != "":
                        pinyin = entry['json_short'][attr_name]
                        continue
            features['pinyin'] = pinyin.split(" | ")[0]

            # pos
            pos_counts = {}
            for entry in entries:
                for attr_name in entry['json_short']:
                    if "_pos" in attr_name and entry['json_short'][attr_name] != "":
                        attr_value = entry['json_short'][attr_name]


                        for pair in re.split(r"\s*\|\s*",attr_value):
                            parts = pair.split(":")
                            pos = parts[0]
                            count = 1
                            if ":" in pair:
                                count = int(parts[1])

                            if pos in pos_counts:
                                pos_counts[pos] += count
                            else:
                                pos_counts[pos] = count

            if len(pos_counts) == 0:
                features['main_pos'] = ''
            else:
                features['main_pos'] = max(pos_counts, key=pos_counts.get)
#            print(          features['main_pos'])

            total_count = sum(pos_counts.values())

            features["total_count"] = total_count

            pos_perc_pairs = []

            for pos in sorted(pos_counts, key=pos_counts.get, reverse=True):
                if pos_counts[pos] / total_count >= 0.05:
                    pos_perc_pairs.append(f"{pos}:{round(pos_counts[pos]/total_count,2)}")

            features["pos_distrib"] = "|".join(pos_perc_pairs)



            headword2features[headword] = features            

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


print ("\t".join(['headword','pronunc','freq_ppm','main_pos','pos_distrib']))
for headword in headwords_list:
    print("\t".join([headword,
                     headword2features[headword]['pinyin'],
                     str(round(1000000*headword2features[headword]['total_count']/total_corpus_size,2)),
                     headword2features[headword]['main_pos'],
                     headword2features[headword]['pos_distrib']]))