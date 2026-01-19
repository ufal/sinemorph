#!/usr/bin/env bash

# get all sources like 《xxx》 from moedict.u8 and print one per line
cat moedict.u8|\
perl -Mutf8 -C -nlE'say (join("\n",@sources)) if @sources = ($_ =~ /(《.+?》)/g)' > quoted-sources.u8
# then count frequency of each source and sort by frequency
cat quoted-sources.u8 | sort | uniq -c | sort -nr > quoted-sources-freq.u8

# extract only the top-level sources (remove anything after ．, i.e. parts, chapters, etc.)
cat quoted-sources.u8| perl -Mutf8 -C -plE's/．.*》/》/' > quoted-sources-only-top-level.u8
# then count frequency of each top-level source and sort by frequency
cat quoted-sources-only-top-level.u8 | sort | uniq -c | sort -nr > quoted-sources-top-level-freq.u8

echo "Sources Extracted. Frequency counts:"
wc -l quoted*
