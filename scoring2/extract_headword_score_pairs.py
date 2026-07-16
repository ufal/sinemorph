#!/usr/bin/env python3

import sys

headword = ""

for line in sys.stdin:
    columns = line.rstrip().split("\t")
    print(columns)
    if columns[0] == "HEADWORD_LINE":
        headword = columns[1]
#        print(f"headword {headword}")

    elif columns[0] in ['1','2','3','4']:
        print(headword + "\t" + columns[0])
        headword = ""
    
