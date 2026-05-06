#!/bin/env python3

"""
Filters rows in the unified lemmas based on computed scores.
"""


import sys
import math

# read attribute names from the header
header_line = sys.stdin.readline().rstrip()
column_names = header_line.split("\t")

# the rest
for line in sys.stdin:
    values = line.rstrip("\r\n").split("\t")
    row_dict = dict(zip(column_names, values))
#    print(row_dict)
    
    score = 0
    
    weights = ""
    
    if row_dict['cedict_pinyin']:
    	score += 2
    	weights += " + "+str(2)
    	
    if row_dict['moedict_meaning_zh']:
    	score += 3
    	weights += " + "+str(3)

    	
    if row_dict['wiktionary_pos']:
    	score += 0.5
    	weights += " + "+str(0.5)
    	
    if row_dict['intercorp_freq']:
    	freq_sum = sum ([int(value) for value in row_dict['intercorp_freq'].split(" | ")])
    	score += 0.5*math.log10(freq_sum)
    	weights += " + "+str(0.5*math.log10(freq_sum))
    	
    	
    if row_dict['leipzig_freq']:
    	freq_sum = sum ([int(value) for value in row_dict['leipzig_freq'].split(" | ")])
    	score += 0.5*math.log10(freq_sum)
    	weights += " + "+str(0.5*math.log10(freq_sum))
    	
    if row_dict['intercorp_freq'] and row_dict['leipzig_freq']: # dispersion bonus
    	score += 1
    	weights += " + "+str(1)
    	
    print(line.rstrip()+"\t"+str(score)+"\t"+weights)
    	
    	
    	
