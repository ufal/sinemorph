all: aggregate_entries merge_entries filter

aggregate_entries:
	./gather_interim_data.py > aggregated_interim.tsv

merge_entries:
	cat aggregated_interim.tsv | ./merge_entries.py > report_from_merge.tsv

sample:	
	cat report_from_merge.tsv | ./extract_random_sample.py > sample.tsv

filter:
	cat report_from_merge.tsv | ./filter_headwords.py > filtered_report.tsv

sample1000:
	cat filtered_report.tsv | ./extract_random_sample.py > sample1000.tsv
