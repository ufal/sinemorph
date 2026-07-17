all:
	cat ../scoring2/data/FINAL_HEADWORD_LIST.tsv | ./add_columns_to_selected_headwords.py > tmp.unsorted
	cat tmp.unsorted | head -n1 > sinemorph-0.5.tsv
	cat tmp.unsorted | tail -n +2 | sort -nr -t '	' -k 3 >> sinemorph-0.5.tsv
