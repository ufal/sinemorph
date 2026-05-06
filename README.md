# Sinemorph Project

A repo (perhaps a provisional one) for developing a word-formation database of Chinese lexemes.

## Getting Started

This project has been updated to follow a standard data pipeline format. 

### Prerequisites

Install the required python dependencies:
```bash
pip install -r requirements.txt
```

### Directory Structure

- `data/raw/`: External, original source data (e.g. CEDICT, Intercorp, Leipzig, Moedict, Wiktionary).
- `data/interim/`: Intermediate outputs from scripts (intersections, unified schemas).
- `data/processed/`: Final aggregated or computed files.
- `scripts/`: Contains Python and bash scripts used in the Makefile pipeline.

### Running the Pipeline

A unified `Makefile` is located in the root. You can run individual data stages or the entire pipeline using `make`:

```sh
# Clean the generated outputs in interim/ and processed/
make clean

# Run the complete pipeline
make all

# Run specific stages (see Makefile for all targets):
make build-unified
make merge-unified
make intersections
```

## Notes about processing
Perl handles unicode well and can support the latest Unicode features.
- `perl -C -nlE` is useful for setting up Unicode IO + @ARGV
- `\p{Han}` … character property set to *Han (=Chinese) script*
    - means Chinese characters (called "CJK Ideographs" in Unicode), but also radicals, special codepoints for individual strokes, and several other Chinese-related graphemes that are not regular characters.
- `\p{Unified_Ideograph}` … practically the same as the Han script, but without those other things, just the classical characters, that are also used by Korean and Japanese. This is the meaning of Unified Ideographs, it means CJK unified, not any ideographs in other scripts of the world.


CSVKit is good for processing the tables: 
- https://csvkit.readthedocs.io/en/latest/
- `pip install csvkit`

## Tagging with Trankit
The pipeline uses [Trankit](https://github.com/nlp-uoregon/trankit) (Version `1.1.1`) for POS tagging and dependency parsing of the Chinese corpora (e.g., Leipzig).
- The `run_trankit.py` script includes GPU support (activated automatically if a CUDA-capable GPU is detected or via the `--gpu` flag) to significantly speed up processing.
- Note: The `trankit` library in the virtual environment was patched to use the Hugging Face mirror (`huggingface.co/uonlp/trankit`) for model downloads, as the original University of Oregon servers were unreliable.

## Related stuff
The SoTA (few years ago) segmenter: https://github.com/fxsjy/jieba/
- should be much better than whatever was used to segment Araneum Sinicum