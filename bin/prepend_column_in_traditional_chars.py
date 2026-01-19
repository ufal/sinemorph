#!/usr/bin/env python3

import csv
import sys
from opencc import OpenCC

cc = OpenCC("s2t")  # Simplified → Traditional

def process_tsv():
    reader = csv.reader(sys.stdin, delimiter="\t")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")

    for row in reader:
        if not row:
            writer.writerow(row)
            continue

        simplified = row[0]
        traditional = cc.convert(simplified)

        writer.writerow([traditional] + row)

if __name__ == "__main__":
    process_tsv()
