#!/usr/bin/env python3

import sys
import json
import math

headwords_dict = {}

headwords_list = []
headword2score = {}
headword2features = {}

# first, read headwords which we are interested in
for line in sys.stdin:
    headword, score = line.rstrip().split("\t")
    headwords_dict[headword] = len(headwords_list)
    headwords_list.append(headword)
    headword2score[headword]=score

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

            # lenght of the word in characters
            features["num_length"] = len(headword)

            # presence of headword in individual resources
            features['cat_signature'] = short_signature
            for resource_code in ['ced','int','lei','moe','wik']:
                if resource_code[0].upper() in short_signature:
                    features[f"bin_{resource_code}"] = 1
                else:
                    features[f"bin_{resource_code}"] = 0

            # POS tags in individual resources, always only the first one considered

            for resource in ["moe","wik"]:
                pos = "unknown"
                attr_name = f"{resource}_pos"
                for entry in entries:
                    if attr_name in entry["json_short"]:
                        pos = entry["json_short"][attr_name].split(" ")[0] # thins like "NOUN | VERB"
                        continue
                features["cat_"+attr_name] = pos

            for resource in ["int","lei"]:
                pos = "unknown"
                attr_name = f"{resource}_pos"
                freq = 0
                for entry in entries:
                    if attr_name in entry["json_short"]:
                        freq = int(entry["json_short"][resource+"_freq"])
                        pos = entry["json_short"][attr_name].split(":")[0] # "ADV:226 | ADJ:11"
                        continue
                features["cat_"+attr_name] = pos
                features[f"num_{resource}_log2_freq"] = round(math.log2(1+freq),2)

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


for headword in headwords_list:
    print("\t".join([headword, json.dumps(headword2features[headword]), headword2score[headword]]))