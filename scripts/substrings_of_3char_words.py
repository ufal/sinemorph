#!/usr/bin/env python3

"""
Analyzes 3-character words to find common potentially invalid morphological substrings.
"""


import sys

mydict = {}


def in_my_dict(substr):
    if substr in mydict:
        return "Yes"
    else:
        return "No"


for line in sys.stdin:
    word = line.rstrip()
    mydict[word] = 1


for three_char_word in [word for word in mydict if len(word) == 3]:

    first_unigram = three_char_word[0:1]
    second_unigram = three_char_word[1:2]
    third_unigram = three_char_word[2:3]
    first_bigram = three_char_word[0:2]
    second_bigram = three_char_word[1:3]

    substrings = [
        first_unigram,
        second_unigram,
        third_unigram,
        first_bigram,
        second_bigram,
    ]

    print(
        f"{three_char_word}\t"
        + "\t".join([substr + " " + in_my_dict(substr) for substr in substrings])
        + "\t"
        + "".join([in_my_dict(substr) for substr in substrings])
    )
