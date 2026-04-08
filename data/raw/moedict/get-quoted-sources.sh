#!/usr/bin/env bash

# get all sources like 《xxx》 from moedict.csv and print one per line
cat moedict.csv|\
perl -Mutf8 -C -nlE'say (join("\n",@sources)) if @sources = ($_ =~ /(《.+?》)/g)' > quoted-sources.txt
# then count frequency of each source and sort by frequency
cat quoted-sources.txt | sort | uniq -c | sort -nr > quoted-sources-freq.txt

# extract only the top-level sources (remove anything after ．, i.e. parts, chapters, etc.)
cat quoted-sources.txt| perl -Mutf8 -C -plE's/．.*》/》/' > quoted-sources-only-top-level.txt
# then count frequency of each top-level source and sort by frequency
cat quoted-sources-only-top-level.txt | sort | uniq -c | sort -nr > quoted-sources-top-level-freq.txt

echo "Sources Extracted. Frequency counts:"
wc -l quoted*
