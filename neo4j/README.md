# Neo4j Graph Database Setup & Ingestion for Sinemorph

This directory contains the pipeline for modeling **Sinemorph 0.6** as a Chinese morphological graph in Neo4j.

The graph models words, their constituent morphemes (character + Pinyin syllable pairings), and the morphological relations connecting them, with rule-based affixation detection.

---

## 1. Architecture & Pipeline Overview

The pipeline runs in four ordered stages:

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
    S4 --> U[(:morpheme {pinyin: '#AMBIGUOUS'})]
    U --> E2[-(:morph_ambiguity)->]
    E2 --> M
```

| Step | Script | Target | Count | Description |
| :---: | :--- | :---: | :---: | :--- |
| **1** | `neo4j/import_words.py` | Nodes: `:word` | **124,028** | Headword lexical entries |
| **2** | `neo4j/import_morphemes.py` | Nodes: `:morpheme` | **12,244** | Distinct character-syllable pairings |
| **3** | `neo4j/connect_words_to_morphemes.py` | Edges: `[:contains_morph]` | **304,257** | Word-to-morpheme relations with position & affix type |
| **4** | `neo4j/connect_ambiguous_morphemes.py` | Nodes & Edges | **2,097** umbrella nodes<br>**4,787** `[:morph_ambiguity]` | Connects polyphonic morphemes under umbrella parent nodes |

---

## 2. Graph Schema & Attributes

### A. Node Label `:word`
* **Uniqueness Constraint**: `(:word {headword})` is unique.

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `headword` | `String` | `"中国"` | Unique headword string |
| `pinyin` | `String` | `"Zhong1 guo2"` | CEDICT/Moedict multi-reading Pinyin |
| `freq_ppm` | `Float` | `1563.42` | Corpus frequency in Parts Per Million |
| `main_pos` | `String` | `"NOUN"` | Dominant Part-of-Speech tag |
| `pos_distrib`| `String` | `"NOUN:0.98 | PROPN:0.02"` | Corpus POS distribution breakdown |

### B. Node Label `:morpheme`
* **Uniqueness Constraint**: `(:morpheme {morpheme_id})` is unique.
* Because Chinese characters can be polyphonic (多音字, e.g. `行` as `xing2` vs. `hang2`), specific morphemes are identified by the composite pairing of character + pronunciation (`morpheme_id = '{morph}_{pinyin}'`).
* Polyphonic characters also possess an umbrella parent morpheme (`pinyin = '#AMBIGUOUS'`).

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `morpheme_id` | `String` | `"行_hang2"`, `"行_#AMBIGUOUS"` | Unique identifier (`{morph}_{pinyin}`) |
| `morph` | `String` | `"行"` | Single Chinese character |
| `pinyin` | `String` | `"hang2"`, `"#AMBIGUOUS"` | Pinyin syllable (capitalization preserved) or `'#AMBIGUOUS'` |
| `is_ambiguous` | `Boolean` | `false`, `true` | `true` only for umbrella parent morphemes |
| `is_proper_name`| `Boolean` | `false` | `true` if capitalized or from a PROPN headword |

### C. Relationship `[:contains_morph]`
* Direction: `(:word)-[:contains_morph]->(:morpheme)`

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `position` | `Integer` | `0, 1, 2...` | 0-indexed position of the morpheme in the word |
| `morpheme_type`| `String` | `'root'` | Morphological classification: `'root'`, `'prefix'`, `'suffix'`, `'infix'` |

### D. Relationship `[:morph_ambiguity]`
* Direction: `(:morpheme {pinyin: '#AMBIGUOUS'})-[:morph_ambiguity]->(:morpheme {pinyin: <reading>})`
* Connects the general character umbrella node to all its concrete pronunciation variants.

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
```

### Ingestion into Neo4j
Execute the four scripts in sequence:
```bash
# Step 1: Import 124,028 :word nodes
python neo4j/import_words.py

# Step 2: Import 12,244 :morpheme nodes
python neo4j/import_morphemes.py

# Step 3: Connect words to morphemes (304,257 edges)
python neo4j/connect_words_to_morphemes.py

# Step 4: Connect polyphonic morphemes to umbrella parents (2,097 umbrella nodes, 4,787 edges)
python neo4j/connect_ambiguous_morphemes.py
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

// 5. Query words connected across any pronunciation of a polyphonic character
MATCH (u:morpheme {morph: '行', pinyin: '#AMBIGUOUS'})-[:morph_ambiguity]->(m:morpheme)<-[:contains_morph]-(w:word)
RETURN m.pinyin, count(w) AS word_count, collect(w.headword)[..5] AS sample_words
ORDER BY word_count DESC;

// 6. Find the top 10 most polyphonic characters in the dictionary
MATCH (u:morpheme {pinyin: '#AMBIGUOUS'})-[r:morph_ambiguity]->(m:morpheme)
RETURN u.morph AS character, count(m) AS readings, collect(m.pinyin) AS pinyins
ORDER BY readings DESC
LIMIT 10;
```
