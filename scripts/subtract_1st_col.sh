#!/usr/bin/env bash

file1="$1"
file2="$2"

cut -f1 "$file1" | sort -u > tmp1
cut -f1 "$file2" | sort -u > tmp2

comm -23 tmp1 tmp2

rm tmp1 tmp2
