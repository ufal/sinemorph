aggregate_entries:
	./gather_interim_data.py > aggregated_interim.tsv

merge_entries:
	cat aggregated_interim.tsv | ./merge_entries.py > report_from_merge.tsv
	
sample:	
	cat report_from_merge.tsv | ./extract_random_sample.py > sample.tsv
