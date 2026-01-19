A repo (perhaps a provisional one) for developing a word-formation database of Chinese lexemes.



# Notes about processing
Perl handles unicode well and can supports the latest Unicode features.
- `perl -C -nlE` is useful for setting up Unicode IO + @ARGV
- `\p{Han}` … character property set to *Han (=Chinese) script*
    - means Chinese characters (called "CJK Ideographs" in Unicode), but also radicals, special codepoints for individual strokes, and several other Chinese-related graphemes that are not regular characters.
- `\p{Unified_Ideograph}` … practically the same as the Han script, but without those other things, just the classical characters, that are also used by Korean and Japanese. This is the meaning of Unified Ideographs, it means CJK unified, not any ideographs in other scripts of the world.


CSVKit is good for processing the tables: 
- https://csvkit.readthedocs.io/en/latest/
- `pip install csvkit`

## Related stuff
The SoTA (few years ago) segmenter: https://github.com/fxsjy/jieba/
- should be much better than whatever was used to segment Araneum Sinicum

## Python dependencies

pip install opencc-python-reimplemented
pip install csvkit