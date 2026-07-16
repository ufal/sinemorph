extract_pairs:
	cat data/hand_annotated_sample1000.tsv | ./extract_headword_score_pairs.py > data/all_headword_score_pairs.tsv
	cat data/all_headword_score_pairs.tsv | ./split-train-dev-test.py

add_features:
	cat data/train-list.tsv | ./add_features_to_lists.py > data/train-list-with-features.tsv
	cat data/dev-list.tsv | ./add_features_to_lists.py > data/dev-list-with-features.tsv
	cat data/test-list.tsv | ./add_features_to_lists.py > data/test-list-with-features.tsv

train:
	./train.py   data/train-list-with-features.tsv model.joblib

predictdev:
	./predict.py  data/dev-list-with-features.tsv model.joblib  > data/dev-predicted.tsv

preparecharts:
	less data/dev-predicted.tsv | sort -t '	' -k4,4g  | cut -f3 > data/barchart.tsv

barcharts:
	./draw_barcharts.py  data/barchart.tsv

lineplot:
	./draw_line_plot.py data/barchart.tsv

subtract:
	awk -F '\t' -v OFS='\t' '{print $$0, $$3-$$4}' data/dev-predicted.tsv > prac

prepare_list_of_all:
	cat ../merge2/filtered_report.tsv | grep HEADW | cut -f2 |  perl -ne 'chomp;print "$$_\t0\n"' | ./add_features_to_lists.py  > data/all_filtered_headwords.tsv

predict_all:
	./predict.py  data/all_filtered_headwords.tsv model.joblib > data/scored_all_filtered_headwords.tsv

sort_all:
	cat data/scored_all_filtered_headwords.tsv | sort -t '	' -k4,4g -nr > data/sorted_scored_all_filtered_headwords.tsv

finalcutoff:
	cat data/sorted_scored_all_filtered_headwords.tsv | head -n 130000 > data/FINAL_HEADWORD_LIST.tsv
