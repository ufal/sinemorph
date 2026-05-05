all: download

download:
	curl -fL --retry 3 --retry-delay 2 -o downloaded.zip 'https://cc-cedict.org/editor/editor_export_cedict.php?c=zip&v=0'
	$(PYTHON) -m zipfile -e downloaded.zip .

