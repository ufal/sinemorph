# Neo4j Graph Database Setup & Ingestion for Sinemorph

This directory contains the pipeline for modeling **Sinemorph 0.6** as a Chinese morphological graph in Neo4j.

The graph models words, their constituent morphemes (character + Pinyin syllable pairings), and the morphological relations connecting them, with rule-based affixation detection.

---

## 1. Architecture & Pipeline Overview

The pipeline runs in five ordered stages:

```mermaid
flowchart TD
    TSV[sinemorph-0.6.tsv] --> S1[1. import_words.py]
    TSV --> S2[2. import_morphemes.py]
    TSV --> S3[3. connect_words_to_morphemes.py]
    S1 --> W[(:word)]
    S2 --> M[(:morpheme)]
    S3 --> E1[-(:contains_morph)->]
    W --- E1
    E1 --- M
    M --> S4[4. connect_ambiguous_morphemes.py]
    S4 --> U1[(:morpheme {pinyin: '#AMBIGUOUS'})]
    U1 --> E2[-(:morph_ambiguity)->]
    E2 --> M
    W --> S5[5. split_ambiguous_words.py]
    S5 --> U2[(:word {pinyin: '#AMBIGUOUS'})]
    U2 --> E3[-(:word_ambiguity)->]
    E3 --> W_CHILD[(:word {pinyin: <reading>})]
```

| Step | Script | Target | Count | Description |
| :---: | :--- | :---: | :---: | :--- |
| **1** | `neo4j/import_words.py` | Nodes: `:word` | **124,028** | Headword lexical entries |
| **2** | `neo4j/import_morphemes.py` | Nodes: `:morpheme` | **10,733** | Tone-merged character-syllable pairings across 9,554 characters |
| **3** | `neo4j/connect_words_to_morphemes.py` | Edges: `[:contains_morph]` | **300,949** | Word-to-morpheme relations with position & affix type |
| **4** | `neo4j/connect_ambiguous_morphemes.py` | Nodes & Edges | **1,050** umbrella nodes<br>**2,229** `[:morph_ambiguity]` | Connects polyphonic morphemes (letter differences) under umbrella parent nodes |
| **5** | `neo4j/split_ambiguous_words.py` | Nodes & Edges | **1,632** ambiguous parents<br>**3,383** child `:word` nodes<br>**3,383** `[:word_ambiguity]` | Splits letter-differing words by pronunciation; resolves POS via Moedict |

---

## 2. Graph Schema & Attributes

### A. Node Label `:word`
* **Uniqueness Constraint**: `(:word {word_id})` is unique.
* **Search Index**: Indexed on `w.headword` for fast lookup.
* **Word Ambiguity**: Headwords with pronunciations differing in base letters are transformed into ambiguous umbrella parents (`pinyin = '#AMBIGUOUS'`), with separate child `:word` nodes for each pronunciation variant. Tone-only differences (e.g. `ma4` vs `ma5`, `kan1` vs `kan4`) are preserved combined without splitting.

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `word_id` | `String` | `"中国_Zhong1 guo2"`, `"行_#AMBIGUOUS"`, `"行_hang2"` | Unique identifier (`{headword}_{pinyin}`) |
| `headword` | `String` | `"中国"`, `"行"` | Headword character string |
| `pinyin` | `String` | `"Zhong1 guo2"`, `"#AMBIGUOUS"`, `"hang2"` | Specific Pinyin reading or `'#AMBIGUOUS'` |
| `is_ambiguous` | `Boolean` | `false`, `true` | `true` only for parent umbrella word nodes |
| `freq_ppm` | `Float` | `1563.42` | Corpus frequency in Parts Per Million |
| `main_pos` | `String` | `"NOUN"`, `"VERB"` | Part-of-Speech tag (resolved via Moedict for child nodes) |
| `pos_distrib`| `String` | `"NOUN:0.98 | PROPN:0.02"` | Corpus POS distribution breakdown |

### B. Node Label `:morpheme`
* **Uniqueness Constraint**: `(:morpheme {morpheme_id})` is unique.
* **Tone-Merging**: Syllable pronunciations differing *only* in tone digits (1–5) are unified into a single `:morpheme` node (e.g. `个_ge3 / ge4 / ge5`, `中_zhong1 / zhong4`, `行_hang2 / hang4 / hang5`).
* **Parent Ambiguity**: Characters whose readings differ *only* by tone do **not** have an `#AMBIGUOUS` parent node. Only true polyphonic characters (多音字 with distinct base letters, e.g. `行` as `hang`, `heng`, `xing`) possess an umbrella parent morpheme (`pinyin = '#AMBIGUOUS'`).

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `morpheme_id` | `String` | `"行_hang2 / hang4 / hang5"`, `"行_#AMBIGUOUS"` | Unique identifier (`{morph}_{pinyin}`) |
| `morph` | `String` | `"行"` | Single Chinese character |
| `pinyin` | `String` | `"hang2 / hang4 / hang5"`, `"#AMBIGUOUS"` | Pinyin syllable(s) or `'#AMBIGUOUS'` |
| `is_ambiguous` | `Boolean` | `false`, `true` | `true` only for umbrella parent morphemes |
| `is_proper_name`| `Boolean` | `false` | `true` if capitalized or from a PROPN headword |

### C. Relationship `[:contains_morph]`
* Direction: `(:word)-[:contains_morph]->(:morpheme)`
* **Factorization on Split Words**:
  - **Common Morphemes**: If a character position has the exact same pronunciation across all readings of a headword (e.g. `创_chuang1 / chuang4` in `重创`), it connects directly to the ambiguous parent node `(:word {pinyin: '#AMBIGUOUS'})`.
  - **Differentiating Morphemes**: If a character position varies across readings (e.g. `重_chong2` vs `重_zhong4` in `重创`), each variant connects strictly to its corresponding child word node.

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `position` | `Integer` | `0, 1, 2...` | 0-indexed position of the morpheme in the word |
| `morpheme_type`| `String` | `'root'` | Morphological classification: `'root'`, `'prefix'`, `'suffix'`, `'infix'` |

### D. Relationship `[:morph_ambiguity]`
* Direction: `(:morpheme {pinyin: '#AMBIGUOUS'})-[:morph_ambiguity]->(:morpheme {pinyin: <reading>})`
* Connects the general character umbrella node to all its concrete base-letter pronunciation variants.

### E. Relationship `[:word_ambiguity]`
* Direction: `(:word {pinyin: '#AMBIGUOUS'})-[:word_ambiguity]->(:word {pinyin: <reading>})`
* Connects an ambiguous headword umbrella node to its pronunciation-specific child lexical entries.


---

## 3. Affix Rules & Safeguards

The classification of `morpheme_type` is determined by position and affix inventories:

### Affix Inventories
* **Prefixes**: `第`, `啊`
* **Infixes**: `得`, `不`
* **Derivational Suffixes**: `子`, `儿`, `头`, `巴`, `化`, `性`, `者`
* **Grammatical Suffixes**: `了`, `着`, `过`, `们`, `门`

### Rules & Parsing Logic
1. **Single-Character Words**: Always marked as `'root'`.
2. **Prefix Peeling (Forward)**:
   - Starting from `position = 0` up to `len - 2`, characters matching prefixes are marked as `'prefix'`.
3. **Suffix Peeling (Backward)**:
   - Starting from the last character `position = len - 1` backwards down to `1`, characters matching the suffix list are marked as `'suffix'`.
   - Supports stacked suffixes (e.g. `人性化` $\rightarrow$ `化` is suffix, `性` is suffix; `老头儿` $\rightarrow$ `儿` is suffix, `头` is suffix).
4. **Infix Detection**:
   - For characters strictly inside a word (`0 < position < len - 1`), if matching `得` or `不` and not already marked as an affix, marked as `'infix'` (e.g. `吃不消`, `对得起`).
5. **Default**: All other positions are marked as `'root'`.

### Safeguard: Root Preservation
Characters like `儿`, `子`, `头`, `性`, `过` are polysemous—they function as suffixes in compounds, but also as free roots.
* **Safeguard**: `position = 0` can **never** be marked as a `suffix`.
* This prevents words like `儿子` (`er2 zi5`), `头儿` (`tou2 r5`), `性子` (`xing4 zi5`), or `儿化` (`er2 hua4`) from losing their root. In `儿子`, `儿` (position 0) remains `'root'` while `子` (position 1) is `'suffix'`. Every word is guaranteed to possess at least one root.

---

## 4. Execution Guide

### Prerequisites
```bash
pip install neo4j python-dotenv
```

Configure `neo4j/.env` with your instance credentials:
```ini
NEO4J_URI=neo4j+s://<instance-id>.databases.neo4j.io
NEO4J_USER=UFAL
NEO4J_PASSWORD=your_password
NEO4J_DATABASE=neo4j
```

### Dry Runs (Validate Data Parsing Offline)
```bash
# 1. Test word parsing
python neo4j/import_words.py --dry-run

# 2. Test morpheme extraction
python neo4j/import_morphemes.py --dry-run

# 3. Test relationship extraction & affix rules
python neo4j/connect_words_to_morphemes.py --dry-run

# 4. Test ambiguous umbrella morphemes
python neo4j/connect_ambiguous_morphemes.py --dry-run

# 5. Test ambiguous word splitting & review files generation
python neo4j/split_ambiguous_words.py --dry-run
```

### Ingestion into Neo4j
Execute the five scripts in sequence:
```bash
# Step 1: Import 124,028 :word nodes
python neo4j/import_words.py

# Step 2: Import 10,733 tone-merged :morpheme nodes
python neo4j/import_morphemes.py

# Step 3: Connect words to morphemes (300,949 edges)
python neo4j/connect_words_to_morphemes.py

# Step 4: Connect polyphonic morphemes to umbrella parents (1,050 umbrella nodes, 2,229 edges)
python neo4j/connect_ambiguous_morphemes.py

# Step 5: Split ambiguous words into parent + child nodes (1,632 parents, 3,383 children, 3,383 edges)
python neo4j/split_ambiguous_words.py
```

---

## 5. Cypher Exploration Queries

```cypher
// 1. Inspect a compound word and all its constituent morphemes
MATCH (w:word {headword: '人性化'})-[r:contains_morph]->(m:morpheme)
RETURN w.headword, r.position, r.morpheme_type, m.morph, m.pinyin
ORDER BY r.position;

// 2. Find words containing an infix
MATCH (w:word)-[r:contains_morph {morpheme_type: 'infix'}]->(m:morpheme)
RETURN w.headword, w.pinyin, m.morph
LIMIT 10;

// 3. Find words with stacked suffixes (words with more than 1 suffix)
MATCH (w:word)-[r:contains_morph {morpheme_type: 'suffix'}]->(m:morpheme)
WITH w, count(r) AS suffix_count
WHERE suffix_count > 1
RETURN w.headword, w.pinyin, suffix_count
ORDER BY suffix_count DESC
LIMIT 15;

// 4. Explore an umbrella morpheme and all its pronunciation readings
MATCH (u:morpheme {morph: '行', pinyin: '#AMBIGUOUS'})-[r:morph_ambiguity]->(variant:morpheme)
RETURN u.morph, variant.pinyin, variant.morpheme_id;

// 5. Explore an ambiguous word and its specific pronunciation child nodes with resolved POS
MATCH (parent:word {headword: '重创', pinyin: '#AMBIGUOUS'})-[r:word_ambiguity]->(child:word)
RETURN parent.headword, child.pinyin, child.main_pos, child.word_id;

// 6. Traverse from a specific child word directly to its constituent morpheme readings
MATCH (child:word {headword: '重创'})-[r:contains_morph]->(m:morpheme)
RETURN child.word_id, child.pinyin, child.main_pos, r.position, r.morpheme_type, m.morpheme_id;

// 7. Find top polyphonic words split in the dictionary
MATCH (parent:word {pinyin: '#AMBIGUOUS'})-[r:word_ambiguity]->(child:word)
RETURN parent.headword AS headword, count(child) AS num_readings, collect(child.pinyin + ' [' + child.main_pos + ']') AS readings
ORDER BY num_readings DESC
LIMIT 10;
```

---

## 6. Moedict Reference Extraction Pipelines

### A. Morpheme (Character + Pinyin) to POS Mapping
Extracts all free/syntactic single-character morpheme pronunciations along with their Chinese and Universal Dependencies (UPOS) parts of speech (bound morphemes without POS are filtered out):

```bash
# Generate filtered JSON and TSV reference mappings in neo4j/output/
python neo4j/extract_pinyin_pos.py

# Or run with --dry-run to inspect polyphone stats without writing files:
python neo4j/extract_pinyin_pos.py --dry-run
```

* **`neo4j/output/morpheme_pinyin_pos.json`**: Hierarchical map of `character -> pinyin -> { bopomofo, zh_pos, upos }` across 11,161 characters.
* **`neo4j/output/morpheme_pinyin_pos.tsv`**: Flat table with columns `character`, `pinyin`, `bopomofo`, `zh_pos`, `upos`, `is_polyphonic` across 12,610 entries.

### B. Bound Morphemes to Compound Words Mapping
Identifies all bound morphemes (黏著語素 / 連綿詞) that cannot stand alone as words and instead redirect to their host compound word (e.g. `㑩` $\rightarrow$ `儸儸`, `蝴` $\rightarrow$ `蝴蝶`, `葡` $\rightarrow$ `葡萄`):

```bash
# Generate bound morphemes TSV and JSON datasets
python neo4j/extract_bound_morphemes.py
```

* **`neo4j/output/bound_morphemes.tsv`**: 1,605 bound morpheme references with columns:
  `character_simp`, `character_trad`, `pinyin`, `bopomofo`, `associated_word_simp`, `associated_word_trad`, `associated_word_pinyin`, `associated_word_zh_pos`, `associated_word_upos`, `reference_text`
* **`neo4j/output/bound_morphemes.json`**: Structured JSON dataset of bound morpheme references.

### C. Word Ambiguity Review Datasets
Generated by `neo4j/split_ambiguous_words.py` for manual verification and linguistic audit:
* **`neo4j/output/split_ambiguous_words_review.tsv`**: All 1,632 words split into 3,383 pronunciation-specific nodes with their resolved POS and resolution method.
* **`neo4j/output/tone_only_words_review.tsv`**: All 2,983 multi-pinyin words whose readings differ only in tone (e.g. `ma4` vs `ma5`, `kan1` vs `kan4`) and remain preserved as single un-split words.



