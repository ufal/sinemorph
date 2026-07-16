#!/usr/bin/env python3
import sys
import random

# Fixed seed -> same shuffle every run
random.seed(42)

# Read from stdin
lines = sys.stdin.readlines()

# Shuffle deterministically
random.shuffle(lines)

# Split
train_lines = lines[:500]
dev_lines = lines[500:750]
test_lines = lines[750:1000]

# Write files
with open("data/train-list.tsv", "w", encoding="utf-8") as f:
    f.writelines(train_lines)

with open("data/dev-list.tsv", "w", encoding="utf-8") as f:
    f.writelines(dev_lines)

with open("data/test-list.tsv", "w", encoding="utf-8") as f:
    f.writelines(test_lines)