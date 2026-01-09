#!/usr/bin/env bash

# Check that exactly one argument was provided
if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <file>" >&2
  exit 1
fi

file="$1"

# Check that the file exists and is a regular file
if [[ ! -f "$file" ]]; then
  echo "Error: '$file' is not a regular file or does not exist." >&2
  exit 1
fi

# number of lines
echo "The total number of lines:"
wc -l < "$file"

echo
echo "Now statistics only for strings contained in the first column:"
echo

echo "The number of distinct lemmas:"
cat $file | cut -f1 | sort | uniq | wc -l
echo

echo "The distribution of the number of repetitions of lemmas:"
cat $file | cut -f1 | sort | uniq -c | sed -E 's/^\s+//' | cut -f1 -d " " | sort | uniq -c | sort -nr
echo

echo "The distribution of lengths of lemmas (in terms of the number of characters):"
cat $file | cut -f1 | perl -CSAD -nlE 'print length($_)' | sort | uniq -c | sort -n -k2,2