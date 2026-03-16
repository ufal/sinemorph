SHELL := bash

intersections:
	mkdir -p tmp

	wc -l input_lemmasets/*/*tsv

	bin/intersect_1st_col.sh input_lemmasets/cedict/cedict.tsv input_lemmasets/moedict/moedict.tsv > tmp/intersection-cedict-moedict.tsv

	bin/intersect_1st_col.sh input_lemmasets/cedict/cedict.tsv input_lemmasets/wiktionary/wiktionary.tsv > tmp/intersection-cedict-wiktionary.tsv

	bin/intersect_1st_col.sh input_lemmasets/moedict/moedict.tsv input_lemmasets/wiktionary/wiktionary.tsv > tmp/intersection-moedict-wiktionary.tsv

	bin/intersect_1st_col.sh tmp/intersection-cedict-moedict.tsv input_lemmasets/wiktionary/wiktionary.tsv > tmp/intersection-all-dicts.tsv

	bin/intersect_1st_col.sh input_lemmasets/intercorp/intercorp.tsv input_lemmasets/leipzig/leipzig.tsv > tmp/intersection-both-corpora.tsv

	bin/intersect_1st_col.sh tmp/intersection-all-dicts.tsv tmp/intersection-both-corpora.tsv > tmp/intersection-all.tsv

	cat input_lemmasets/intercorp/intercorp.tsv input_lemmasets/leipzig/leipzig.tsv | cut -f1 | sort | uniq > tmp/union-both-corpora.tsv

	bin/intersect_1st_col.sh input_lemmasets/cedict/cedict.tsv input_lemmasets/moedict/moedict.tsv | cut -f1 | sort | uniq > tmp/union-both-dicts.tsv

	cat tmp/union-both-corpora.tsv tmp/union-both-dicts.tsv | sort | uniq -d > tmp/any_corp_AND_any_dict.tsv

	wc -l tmp/*tsv

threelettersubstrings:
	cat tmp/any_corp_AND_any_dict.tsv | bin/substrings_of_3char_words.py > 3char_words_with_substrings.tsv
