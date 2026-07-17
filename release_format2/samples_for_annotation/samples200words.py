#!/usr/bin/env python3

import sys
import random

len2headwords = {}

for length in range(5):
    len2headwords[length+1] = []


headword2features = {}

firstline = True
for line in sys.stdin:
    if firstline:
        firstline = False
        continue
    columns = line.rstrip("\n").split("\t")
    headword = columns[0]
    headword2features[headword] = {}
    headword2features[headword]['pinyin'] = columns[1]
    headword2features[headword]['freq_ppm'] = columns[2]
    headword2features[headword]['main_pos'] = columns[3]
    headword2features[headword]['pos_distr'] = columns[4]
    
    len2headwords[len(headword)].append(headword)

first_columns_names = ["headword","pinyin","freq_ppm","main_pos","pos_distr"]

for length in [1,2,3,4,5]:
    filename = f"output/{length}-char.tsv"
    out_fh = open(filename,"w")
    random_headwords = random.sample(len2headwords[length],200)
    
    substr_keys = []

    for substr_len in [i+1 for i in range(length)]:
        for start_index in range(length-substr_len+1):
            to_index = start_index + substr_len -1
  #  for start_index in range(length):
  #      for to_index in range(start_index,length):
            if start_index == 0 and to_index == length-1:
                    continue
            substr_keys.append(f"{start_index+1}-{to_index+1}")

    out_fh.write("\t".join(first_columns_names + substr_keys))
    out_fh.write("\n")

    for headword in random_headwords:
        substr_values = []

        for substr_len in [i+1 for i in range(length)]:
            for start_index in range(length-substr_len+1):
                to_index = start_index + substr_len -1

        #for start_index in range(length):
        #    for to_index in range(start_index,length):
        
                if start_index == 0 and to_index == length-1:
                    continue
                substr = headword[start_index:to_index+1]
                substr_value = "-"
                if substr in headword2features:
                    substr_value = str(headword2features[substr]['freq_ppm'])
                substr_values.append(substr_value)

        columns = [headword] + \
        [headword2features[headword][feature] for feature in first_columns_names[1:]] + \
        substr_values
        out_fh.write("\t".join(columns))
        out_fh.write("\n")


    out_fh.close()