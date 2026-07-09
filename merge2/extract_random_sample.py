#!/usr/bin/env python3

import sys
import random

HEADWORD = "HEADWORD"
SAMPLE_SIZE = 1000


def sample_entries(stream, size):
    reservoir = []
    current = []

    def add_entry(entry):
        if len(reservoir) < size:
            reservoir.append(entry)
        else:
            i = random.randint(0, count[0])
            if i < size:
                reservoir[i] = entry
        count[0] += 1

    count = [0]

    for line in stream:
        if line.startswith(HEADWORD):
            if current:
                add_entry("".join(current))
            current = [line]
        else:
            current.append(line)

    # poslední položka
    if current:
        add_entry("".join(current))

    return reservoir


def main():
    sample = sample_entries(sys.stdin, SAMPLE_SIZE)

    for i, entry in enumerate(sample):
        if i:
            print()
        print(entry, end="")


if __name__ == "__main__":
    main()
