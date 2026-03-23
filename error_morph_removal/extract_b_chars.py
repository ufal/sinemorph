import csv
import os

input_file = "Tříznaková slova a existence jejich podřetězců jako samostatných slov - incorrect, dont use.tsv"
output_file = "filter morphs.txt"

b_chars = set()

with open(input_file, 'r', encoding='utf-8') as f:
    for line_num, line in enumerate(f):
        if line_num == 0:
            continue # skip header
        cells = line.strip('\n').split('\t')
        if not cells or len(cells) < 2:
            continue
            
        word = cells[0].strip()
        if len(word) != 3:
            continue
            
        for i in range(1, len(cells) - 1):
            cell = cells[i].strip()
            next_cell = cells[i+1].strip()
            
            if len(cell) >= 2 and cell[0] in word and cell[1] == ' ':
                if next_cell.lower() == 'b':
                    b_chars.add(cell[0])

# save the list
with open(output_file, 'w', encoding='utf-8') as f:
    for c in sorted(list(b_chars)):
        f.write(c + '\n')

print(f"Extracted {len(b_chars)} characters with 'b' or 'B' next to them.")
