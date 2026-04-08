#!/usr/bin/env python3

import csv
import sys

def normalize_cell(cell: str) -> str:
    # Replace any internal newlines/tabs with spaces
    return " ".join(cell.split())

def csv_to_tsv(infile, outfile):
    reader = csv.reader(infile)
    writer = csv.writer(outfile, delimiter="\t", lineterminator="\n")

    for row in reader:
        clean_row = [normalize_cell(cell) for cell in row]
        writer.writerow(clean_row)

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} input.csv output.tsv", file=sys.stderr)
        sys.exit(1)

    with open(sys.argv[1], newline="", encoding="utf-8") as fin, \
         open(sys.argv[2], "w", newline="", encoding="utf-8") as fout:
        csv_to_tsv(fin, fout)
