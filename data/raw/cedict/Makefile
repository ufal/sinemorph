all: cedict_ts.u8

downloaded.zip:
	curl -fL --retry 3 --retry-delay 2 -o downloaded.zip 'https://cc-cedict.org/editor/editor_export_cedict.php?c=zip&v=0'

cedict_ts.u8: downloaded.zip
	$(PYTHON) -m zipfile -e downloaded.zip .
	$(PYTHON) -c "from pathlib import Path; Path('cedict_ts.u8').touch()"

download: downloaded.zip


