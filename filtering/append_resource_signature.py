#!/bin/env python3

"""
Calculates and appends a character signature denoting the origin sources of each lemma.
"""


import sys
import re

line_number = 1

for line in sys.stdin:
	#print(line.rstrip())
	#continue
	
	line = line.rstrip()
	
	if line_number ==1:
		print(line + "\t" + "resource_signature")
		line_number += 1
	else:
		cols = [re.sub('\s+',' ',value.rstrip()) for value in line.split("\t")] + ["" for x in range(100)]
		#print(f"columns: {len(cols)}\n")
	
		resource_signature = "__"
		#continue
	
		if cols[2] == "": # cedict
			resource_signature += "c"
		else:
			resource_signature += "C"
			
		if cols[6] == "":  # moedict
			resource_signature += "m"
		else:
			resource_signature += "M"
			
		if cols[13] == "":  # wiktionary
			resource_signature += "w"
		else:
			resource_signature += "W"
			
		if cols[20] == "":  # intercorp
			resource_signature += "i"
		else:
			resource_signature += "I"
			
		if cols[23] == "":  # leipzig (shifted by 1 due to new pos column)
			resource_signature += "l"
		else:
			resource_signature += "L"
			
		print(("\t".join([""+value for value in cols[:24]])) +"\t"+resource_signature)	
