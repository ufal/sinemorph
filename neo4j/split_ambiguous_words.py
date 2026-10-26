#!/usr/bin/env python3
"""
Module: Split Ambiguous Word Nodes in Neo4j by Pinyin Reading
--------------------------------------------------------------
Transforms :word nodes that have multiple distinct pronunciations into an
umbrella parent :word node (pinyin='#AMBIGUOUS') connected via [:word_ambiguity]
to specific child :word nodes for each pronunciation.

Key Rules:
1. Tone-only differences are NOT split: If pronunciations differ only in tone numbers
   (e.g. ma4 vs ma5, kan1 vs kan4, ge3 vs ge4), the node is preserved as a single word.
2. Tone variants of the same base letters within a split word are grouped together
   (e.g. for '了', 'liao3' and 'liao4' are grouped into child node 'liao3 / liao4',
   while 'le5' becomes a separate child node).
3. POS Resolution:
   - If headword has only 1 distinct POS in pos_distrib -> assign that POS.
   - If headword has multiple POS -> lookup (headword, pinyin) in morpheme_pinyin_pos.tsv.
   - Fallback: headword's dominant main_pos.
4. Schema & Constraints:
   - Migrates Neo4j constraint from (:word {headword}) to unique (:word {word_id}).
   - Creates index on (:word {headword}).
   - Parent word_id: '{headword}_#AMBIGUOUS'
   - Child word_id: '{headword}_{pinyin}'

Outputs:
  - neo4j/output/split_ambiguous_words_review.tsv
  - neo4j/output/tone_only_words_review.tsv

Usage:
  # Dry-run (generate review files and verify counts without modifying Neo4j):
  python neo4j/split_ambiguous_words.py --dry-run

  # Execute live migration on Neo4j Aura:
  python neo4j/split_ambiguous_words.py
"""

import os
import sys
import csv
import re
import time
import argparse
from collections import defaultdict
from typing import Dict, Any, List, Set, Tuple

# Attempt to load .env from neo4j/ directory or repo root
try:
    from dotenv import load_dotenv
    current_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(current_dir)
    for env_path in [
        os.path.join(current_dir, ".env"),
        os.path.join(repo_root, ".env")
    ]:
        if os.path.exists(env_path):
            load_dotenv(env_path)
            break
except ImportError:
    pass

try:
    from neo4j import GraphDatabase, Driver
except ImportError:
    print("Error: 'neo4j' package is not installed. Please install it with: pip install neo4j")
    sys.exit(1)


# Linguistic Affix inventories for word-morpheme classification (centralized in affix_config, configurable via .env)
try:
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES
except ImportError:
    _neo4j_dir = os.path.dirname(os.path.abspath(__file__))
    if _neo4j_dir not in sys.path:
        sys.path.insert(0, _neo4j_dir)
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES


def classify_morpheme_positions(headword: str) -> List[str]:
    """
    Classifies each character position of a headword into:
    'root', 'prefix', 'suffix', or 'infix'.

    Special restrictions for '不':
    - '不' is only an infix within 3-character words (in 4+ char words it is a root).
    - In 3-character words, if '不' is followed by '是' (.不是), it is a root, not an infix.
    """
    L = len(headword)
    if L <= 1:
        return ["root"] * L

    types = ["root"] * L

    # 1. Prefix peeling forward (from 0 up to L-2)
    for i in range(L - 1):
        if headword[i] in PREFIXES:
            types[i] = "prefix"
        else:
            break

    # 2. Suffix peeling backward (from L-1 down to 1)
    for i in range(L - 1, 0, -1):
        if headword[i] in ALL_SUFFIXES and types[i] != "prefix":
            types[i] = "suffix"
        else:
            break

    # 3. Infix detection (strictly between position 1 and L-2)
    for i in range(1, L - 1):
        if types[i] == "root" and headword[i] in INFIXES:
            # '不' is only an infix within 3-character words (in 4+ char words it is a root)
            if headword[i] == "不" and L != 3:
                continue
            # In 3-character words, if '不' is followed by '是' (.不是), '不' is a root, not an infix
            if headword[i] == "不" and i + 1 < L and headword[i + 1] == "是":
                continue
            types[i] = "infix"

    return types



def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Split multi-pinyin :word nodes in Neo4j into ambiguous parents and child readings."
    )
    parser.add_argument(
        "--uri",
        default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        help="Neo4j connection URI"
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("NEO4J_USER", os.environ.get("NEO4J_USERNAME", "neo4j")),
        help="Neo4j username"
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("NEO4J_PASSWORD", ""),
        help="Neo4j password"
    )
    parser.add_argument(
        "--database",
        default=os.environ.get("NEO4J_DATABASE", "neo4j"),
        help="Target database name"
    )
    parser.add_argument(
        "--tsv",
        default=os.path.join(repo_root, "sinemorph-0.6.tsv"),
        help="Path to sinemorph-0.6.tsv dataset"
    )
    parser.add_argument(
        "--morpheme-pos-tsv",
        default=os.path.join(current_dir, "output", "morpheme_pinyin_pos.tsv"),
        help="Path to morpheme_pinyin_pos.tsv reference file"
    )
    parser.add_argument(
        "--output-dir",
        default=os.path.join(current_dir, "output"),
        help="Directory to save review TSVs"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate and export review files without modifying Neo4j"
    )
    return parser.parse_args()


def get_base_syllables(pinyin_reading: str) -> str:
    """Extracts base letter syllables by removing tone digits 1-5."""
    words = pinyin_reading.split()
    return ' '.join(re.sub(r'[1-5]', '', w).lower() for w in words)


def load_morpheme_pos_lookup(morpheme_tsv_path: str) -> Dict[Tuple[str, str], List[str]]:
    """Loads mapping of (character, pinyin) -> UPOS list from morpheme_pinyin_pos.tsv."""
    lookup = {}
    if not os.path.exists(morpheme_tsv_path):
        print(f"Warning: {morpheme_tsv_path} not found. Running without morpheme POS fallback.")
        return lookup

    with open(morpheme_tsv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            char = row['character'].strip()
            py = row['pinyin'].strip().lower()
            upos_tags = [p.strip() for p in row['upos'].split(',') if p.strip()]
            if char and py and upos_tags:
                lookup[(char, py)] = upos_tags

    print(f"Loaded {len(lookup):,} (character, pinyin) POS references from {morpheme_tsv_path}.")
    return lookup


def analyze_and_group_words(
    dataset_tsv: str,
    morpheme_pos_lookup: Dict[Tuple[str, str], List[str]]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Categorizes all words from sinemorph-0.6.tsv into:
      1. Single reading words (unambiguous, no split)
      2. Tone-only multi-reading words (preserved combined, no split)
      3. Letter-difference multi-reading words (split into ambiguous parent + child nodes)
    """
    print(f"Analyzing words from {dataset_tsv}...")
    single_reading_words = []
    tone_only_words = []
    split_words = []

    with open(dataset_tsv, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for row in reader:
            hw = row['headword'].strip()
            pron = row['pronunc'].strip()
            freq_ppm = float(row['freq_ppm']) if row.get('freq_ppm') else 0.0
            main_pos = row['main_pos'].strip()
            pos_dist = row['pos_distrib'].strip()

            readings = [r.strip() for r in pron.split(' / ') if r.strip()]
            if len(readings) <= 1:
                single_reading_words.append({
                    'headword': hw,
                    'pinyin': pron,
                    'word_id': f"{hw}_{pron}" if pron else hw,
                    'freq_ppm': freq_ppm,
                    'main_pos': main_pos,
                    'pos_distrib': pos_dist
                })
                continue

            # Group readings by base letters
            base_groups = defaultdict(list)
            for r in readings:
                base_groups[get_base_syllables(r)].append(r)

            if len(base_groups) == 1:
                # All readings differ ONLY in tone (e.g. ma4 / ma5) -> DO NOT SPLIT
                tone_only_words.append({
                    'headword': hw,
                    'pinyin': pron,
                    'word_id': f"{hw}_{pron}",
                    'freq_ppm': freq_ppm,
                    'main_pos': main_pos,
                    'pos_distrib': pos_dist,
                    'readings_count': len(readings)
                })
            else:
                # Differ in letters -> SPLIT into parent + children
                distinct_pos = [item.split(':')[0].strip() for item in pos_dist.split('|') if item.strip()]
                has_single_pos = len(distinct_pos) <= 1

                children = []
                for base_letters, group_readings in base_groups.items():
                    child_pinyin = ' / '.join(group_readings)

                    if has_single_pos:
                        resolved_pos = distinct_pos[0] if distinct_pos else main_pos
                        resolution_method = "single_headword_pos"
                    else:
                        # Check morpheme_pinyin_pos.tsv for matching readings
                        matched_upos = []
                        for gr in group_readings:
                            m_pos = morpheme_pos_lookup.get((hw, gr.lower()), [])
                            if m_pos:
                                matched_upos.extend(m_pos)

                        if matched_upos:
                            # Prioritize match that exists in headword's own distribution
                            overlap = [p for p in matched_upos if p in distinct_pos]
                            if overlap:
                                resolved_pos = overlap[0]
                            else:
                                resolved_pos = matched_upos[0]
                            resolution_method = "morpheme_pinyin_pos"
                        else:
                            resolved_pos = main_pos
                            resolution_method = "fallback_main_pos"

                    children.append({
                        'child_pinyin': child_pinyin,
                        'word_id': f"{hw}_{child_pinyin}",
                        'resolved_pos': resolved_pos,
                        'resolution_method': resolution_method,
                        'grouped_readings': group_readings
                    })

                split_words.append({
                    'headword': hw,
                    'parent_word_id': f"{hw}_#AMBIGUOUS",
                    'original_pinyin': pron,
                    'freq_ppm': freq_ppm,
                    'main_pos': main_pos,
                    'pos_distrib': pos_dist,
                    'distinct_pos': distinct_pos,
                    'children': children
                })

    print(f"Analysis Complete:")
    print(f"  - Single-reading words:                {len(single_reading_words):7,d}")
    print(f"  - Tone-only multi-pinyin words:        {len(tone_only_words):7,d} (kept combined)")
    print(f"  - Letter-difference multi-pinyin words: {len(split_words):7,d} (to split into parent + children)")
    return single_reading_words, tone_only_words, split_words


def export_review_files(
    output_dir: str,
    tone_only_words: List[Dict[str, Any]],
    split_words: List[Dict[str, Any]]
):
    """Exports both review datasets to TSV files in output_dir."""
    os.makedirs(output_dir, exist_ok=True)

    # 1. Tone-only review TSV
    tone_tsv = os.path.join(output_dir, "tone_only_words_review.tsv")
    print(f"Exporting tone-only review list to: {tone_tsv}...")
    with open(tone_tsv, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f, delimiter='\t')
        writer.writerow(["headword", "pinyin", "word_id", "main_pos", "pos_distrib", "readings_count"])
        for w in tone_only_words:
            writer.writerow([w['headword'], w['pinyin'], w['word_id'], w['main_pos'], w['pos_distrib'], w['readings_count']])
    print(f"Wrote {len(tone_only_words):,} rows to {tone_tsv}.")

    # 2. Split words review TSV
    split_tsv = os.path.join(output_dir, "split_ambiguous_words_review.tsv")
    print(f"Exporting split candidates review list to: {split_tsv}...")
    with open(split_tsv, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f, delimiter='\t')
        writer.writerow([
            "headword",
            "parent_word_id",
            "original_pinyin",
            "headword_pos_distrib",
            "child_pinyin",
            "child_word_id",
            "child_resolved_pos",
            "pos_resolution_method"
        ])
        for w in split_words:
            for ch in w['children']:
                writer.writerow([
                    w['headword'],
                    w['parent_word_id'],
                    w['original_pinyin'],
                    w['pos_distrib'],
                    ch['child_pinyin'],
                    ch['word_id'],
                    ch['resolved_pos'],
                    ch['resolution_method']
                ])
    print(f"Wrote {sum(len(w['children']) for w in split_words):,} child reading rows to {split_tsv}.")


def migrate_constraints(driver: Driver, database: str):
    """Migrates Neo4j constraints from (:word {headword}) to unique (:word {word_id})."""
    print("\n--- Migrating Neo4j Constraints & Indexes ---")
    with driver.session(database=database) as session:
        # Check and drop old constraint on headword
        try:
            constraints = session.run("SHOW CONSTRAINTS").data()
            for c in constraints:
                if c.get("labelsOrTypes") == ["word"] and "headword" in c.get("properties", []):
                    name = c.get("name")
                    print(f"Dropping obsolete constraint: {name} (on :word {{headword}})...")
                    session.run(f"DROP CONSTRAINT {name}")

            # Create new constraint on word_id
            print("Creating uniqueness constraint on (:word {word_id})...")
            session.run("CREATE CONSTRAINT constraint_word_id IF NOT EXISTS FOR (w:word) REQUIRE w.word_id IS UNIQUE")

            # Create index on headword for fast lookup
            print("Creating index on (:word {headword})...")
            session.run("CREATE INDEX index_word_headword IF NOT EXISTS FOR (w:word) ON (w.headword)")
            print("Constraint migration complete.")
        except Exception as e:
            print(f"  Note: Schema constraint/index migration skipped ({e}). Proceeding...")


def update_standard_and_tone_words(
    driver: Driver,
    database: str,
    words: List[Dict[str, Any]]
):
    """Sets word_id and is_ambiguous=false on all non-split word nodes."""
    total = len(words)
    batch_size = 2000
    num_batches = (total + batch_size - 1) // batch_size
    print(f"\nSetting word_id on {total:,} non-split :word nodes ({num_batches} batches)...")

    cypher_update = """
    UNWIND $batch AS item
    MATCH (w:word {headword: item.headword})
    WHERE (w.is_ambiguous = false OR w.is_ambiguous IS NULL)
      AND w.pos_weight IS NULL
    SET w.word_id = item.word_id,
        w.is_ambiguous = false
    """

    start_time = time.time()
    with driver.session(database=database) as session:
        for i in range(0, total, batch_size):
            batch = words[i:i + batch_size]
            session.run(cypher_update, batch=batch)
            pct = ((i + len(batch)) / total) * 100
            print(f"  Processed {i + len(batch):6,d}/{total:,} words ({pct:5.1f}%)", end="\r", flush=True)

    dt = time.time() - start_time
    print(f"\nUpdated {total:,} words with word_id in {dt:.2f} seconds.")


def execute_word_splits(
    driver: Driver,
    database: str,
    split_words: List[Dict[str, Any]]
):
    """
    Converts qualifying word nodes to ambiguous parents, creates child nodes,
    and links them via reversed [:word_ambiguity] edges: (child)-[:word_ambiguity]->(parent).
    """
    total = len(split_words)
    batch_size = 200
    num_batches = (total + batch_size - 1) // batch_size
    print(f"\nExecuting word split on {total:,} ambiguous headwords ({num_batches} batches)...")

    # Step 0: Clear any existing word_ambiguity relationships to prevent duplicate / obsolete directions
    with driver.session(database=database) as session:
        r = session.run("MATCH ()-[r:word_ambiguity]->() DELETE r")
        summary = r.consume()
        if summary.counters.relationships_deleted > 0:
            print(f"Cleared {summary.counters.relationships_deleted:,} existing word_ambiguity relationships.")

    # Step 1: Update parent node to #AMBIGUOUS
    cypher_parent = """
    UNWIND $batch AS item
    MATCH (p:word)
    WHERE p.headword = item.headword AND p.pos_weight IS NULL
    SET p.pinyin = '#AMBIGUOUS',
        p.word_id = item.parent_word_id,
        p.is_ambiguous = true,
        p.freq_ppm = item.freq_ppm,
        p.pos_distrib = item.pos_distrib
    """

    # Step 2: Create child nodes & [:word_ambiguity] relationships: (parent)-[:word_ambiguity]->(child)
    cypher_children = """
    UNWIND $batch AS item
    MATCH (parent:word {word_id: item.parent_word_id})
    WITH parent, item
    UNWIND item.children AS child_data
    MERGE (child:word {word_id: child_data.word_id})
    SET child.headword = item.headword,
        child.pinyin = child_data.child_pinyin,
        child.main_pos = child_data.resolved_pos,
        child.freq_ppm = item.freq_ppm,
        child.is_ambiguous = false,
        child.ambiguous_construction = parent.ambiguous_construction
    MERGE (parent)-[:word_ambiguity]->(child)
    """

    start_time = time.time()
    with driver.session(database=database) as session:
        for i in range(0, total, batch_size):
            batch = split_words[i:i + batch_size]
            session.run(cypher_parent, batch=batch)
            session.run(cypher_children, batch=batch)
            pct = ((i + len(batch)) / total) * 100
            print(f"  Processed {i + len(batch):5,d}/{total:,} headwords ({pct:5.1f}%)", end="\r", flush=True)

    dt = time.time() - start_time
    print(f"\nAmbiguous word splitting completed in {dt:.2f} seconds.")


def get_base_syllable(syl: str) -> str:
    """Extracts base letter syllable(s) by removing tone digits 1-5."""
    words = syl.split()
    return ' '.join(re.sub(r'[1-5]', '', w).lower() for w in words)


def build_morpheme_lookup(tsv_path: str) -> Dict[Tuple[str, str], str]:
    """Maps each (character, raw_syllable) to its base-grouped morpheme_id."""
    char_base_groups = defaultdict(lambda: defaultdict(set))
    with open(tsv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        p_col = 'pinyin' if 'pinyin' in reader.fieldnames else ('pronunc' if 'pronunc' in reader.fieldnames else None)
        for row in reader:
            hw = row['headword'].strip()
            pron = row[p_col].strip()
            if not hw or not pron:
                continue
            L = len(hw)
            for rd in pron.split(' / '):
                syls = rd.strip().split()
                if len(syls) == L:
                    for c, s in zip(hw, syls):
                        base = get_base_syllable(s)
                        char_base_groups[c][base].add(s)
                elif L == 1:
                    s = rd.strip()
                    base = get_base_syllable(s)
                    char_base_groups[hw][base].add(s)

    lookup = {}
    for c, base_dict in char_base_groups.items():
        for base, s_set in base_dict.items():
            sorted_s = sorted(s_set, key=lambda x: (x.lower(), x))
            mid = f"{c}_{' / '.join(sorted_s)}"
            for s in s_set:
                lookup[(c, s)] = mid
    return lookup


def connect_ambiguous_and_child_words_to_morphemes(
    driver: Driver,
    database: str,
    split_words: List[Dict[str, Any]],
    tsv_path: str
):
    """
    Connects morphemes according to morphological commonality:
      - Common morphemes (exact same pinyin across ALL readings of the headword):
        Connected ONLY to the ambiguous parent node (:word {is_ambiguous: true}).
      - Differentiating morphemes (pinyin varies across readings):
        Connected ONLY to the corresponding child word nodes (:word {is_ambiguous: false}).
    """
    print("\nResetting existing morpheme relationships on ambiguous parent and child words...")
    with driver.session(database=database) as session:
        r1 = session.run("MATCH (p:word {is_ambiguous: true})-[r:contains_morph]->() DELETE r")
        d1 = r1.consume().counters.relationships_deleted
        r2 = session.run("MATCH (:word {is_ambiguous: true})-[:word_ambiguity]->(c:word) MATCH (c)-[r:contains_morph]->() DELETE r")
        d2 = r2.consume().counters.relationships_deleted
        print(f"Cleared {d1:,} parent morpheme edges and {d2:,} child morpheme edges for clean ingestion.")

    print("\nBuilding morpheme lookup table...")
    morpheme_lookup = build_morpheme_lookup(tsv_path)

    print("\nPartitioning common vs. differentiating morphemes...")
    parent_edges = set()
    child_edges = set()

    for w in split_words:
        hw = w['headword']
        pid = w['parent_word_id']
        L = len(hw)
        types = classify_morpheme_positions(hw)

        all_readings = []
        for ch in w['children']:
            all_readings.extend(ch['grouped_readings'])

        for pos in range(L):
            char = hw[pos]
            syls_at_pos = set()
            for rd in all_readings:
                syls = rd.strip().split()
                if len(syls) == L:
                    syls_at_pos.add(syls[pos])
                elif L == 1:
                    syls_at_pos.add(rd.strip())

            m_ids_at_pos = {morpheme_lookup.get((char, s), f"{char}_{s}") for s in syls_at_pos}
            if len(m_ids_at_pos) == 1:
                # Common to ALL readings of the word -> attach ONLY to ambiguous parent
                common_mid = next(iter(m_ids_at_pos))
                parent_edges.add((pid, common_mid, pos, types[pos]))
            else:
                # Differentiating syllable -> attach ONLY to corresponding child nodes
                for ch in w['children']:
                    cid = ch['word_id']
                    for rd in ch['grouped_readings']:
                        syls = rd.strip().split()
                        if len(syls) == L:
                            s = syls[pos]
                            mid = morpheme_lookup.get((char, s), f"{char}_{s}")
                            child_edges.add((cid, mid, pos, types[pos]))
                        elif L == 1:
                            s = rd.strip()
                            mid = morpheme_lookup.get((hw, s), f"{hw}_{s}")
                            child_edges.add((cid, mid, 0, "root"))

    print(f"Common morpheme edges (to ambiguous parents):    {len(parent_edges):,}")
    print(f"Differentiating morpheme edges (to child words): {len(child_edges):,}")

    parent_records = [
        {"word_id": e[0], "morpheme_id": e[1], "position": e[2], "morpheme_type": e[3]}
        for e in parent_edges
    ]
    child_records = [
        {"word_id": e[0], "morpheme_id": e[1], "position": e[2], "morpheme_type": e[3]}
        for e in child_edges
    ]

    cypher_connect = """
    UNWIND $batch AS item
    MATCH (w:word {word_id: item.word_id})
    MATCH (m:morpheme {morpheme_id: item.morpheme_id})
    MERGE (w)-[r:contains_morph {position: item.position}]->(m)
    SET r.morpheme_type = item.morpheme_type
    """

    start_time = time.time()
    batch_size = 1000
    with driver.session(database=database) as session:
        # Ingest parent common edges
        for i in range(0, len(parent_records), batch_size):
            batch = parent_records[i:i + batch_size]
            session.run(cypher_connect, batch=batch)
        print(f"Merged {len(parent_records):,} common morpheme relationships onto ambiguous parents.")

        # Ingest child differentiating edges
        for i in range(0, len(child_records), batch_size):
            batch = child_records[i:i + batch_size]
            session.run(cypher_connect, batch=batch)
        print(f"Merged {len(child_records):,} differentiating morpheme relationships onto child words.")

    dt = time.time() - start_time
    print(f"Morpheme ingestion completed in {dt:.2f} seconds.")


def verify_graph_state(driver: Driver, database: str):
    """Audits the resulting graph state in Neo4j."""
    print("\n" + "=" * 60)
    print("NEO4J WORD GRAPH AUDIT")
    print("=" * 60)
    with driver.session(database=database) as session:
        # Total word nodes
        r = session.run("MATCH (w:word) RETURN count(w) AS total").single()
        print(f"Total :word nodes:                             {r['total']:7,d}")

        # Ambiguous parent words
        r = session.run("MATCH (w:word {is_ambiguous: true}) RETURN count(w) AS total").single()
        print(f"Ambiguous parent (:word) nodes:                {r['total']:7,d}")

        # Word ambiguity edges (parent -> child)
        r = session.run("MATCH (p:word)-[r:word_ambiguity]->(c:word) RETURN count(r) AS total").single()
        print(f"[:word_ambiguity] relationships (parent->child): {r['total']:7,d}")

        # Check contains_morph on ambiguous parents (common morphemes)
        r = session.run("MATCH (p:word {is_ambiguous: true})-[r:contains_morph]->() RETURN count(r) AS total").single()
        print(f"Common contains_morph on ambiguous parents:     {r['total']:7,d}")

        # Check contains_morph on child words (differentiating morphemes)
        r = session.run("""
        MATCH (:word {is_ambiguous: true})-[:word_ambiguity]->(c:word)
        MATCH (c)-[r:contains_morph]->(m:morpheme)
        RETURN count(r) AS total
        """).single()
        print(f"Differentiating contains_morph on child words: {r['total']:7,d}")

        # Sample queries
        sample_words = ['重创', '行', '发行', '了', '和', '传', '个', '吗']
        print("\nShowcase Subgraph Audits:")
        for hw in sample_words:
            records = session.run("""
            MATCH (w:word {headword: $hw})
            OPTIONAL MATCH (w)-[out_amb:word_ambiguity]->(child_target:word)
            OPTIONAL MATCH (parent_src:word)-[in_amb:word_ambiguity]->(w)
            OPTIONAL MATCH (w)-[cm:contains_morph]->(m:morpheme)
            RETURN w.headword AS headword, w.pinyin AS pinyin, w.word_id AS word_id,
                   w.is_ambiguous AS is_ambiguous, w.main_pos AS main_pos,
                   parent_src.word_id AS parent_src,
                   collect(DISTINCT child_target.word_id) AS child_targets,
                   collect(DISTINCT m.morpheme_id + ' (pos:' + toString(cm.position) + ', ' + cm.morpheme_type + ')') AS morphs
            ORDER BY w.is_ambiguous DESC, w.word_id ASC
            """, hw=hw).data()

            for rec in records:
                if rec['is_ambiguous']:
                    children_str = ', '.join(rec['child_targets']) if rec['child_targets'] else 'None'
                    morphs_str = ', '.join(rec['morphs']) if rec['morphs'] else 'None (all positions differ)'
                    print(f"  Parent 【{rec['headword']}】 ({rec['word_id']}):")
                    print(f"    -> Outgoing [:word_ambiguity] Children: {children_str}")
                    print(f"    - Common Morphemes: {morphs_str}")
                else:
                    if rec['parent_src']:
                        print(f"  Child Node 【{rec['word_id']}】:")
                        print(f"    <- Child of Parent: {rec['parent_src']}")
                        print(f"    -> Differentiating Morphemes: {', '.join(rec['morphs'])}")
                    else:
                        print(f"  Unsplit Word 【{rec['headword']}】: pinyin='{rec['pinyin']}', POS='{rec['main_pos']}' (Tone-only preserved)")
                        print(f"    -> Morphemes: {', '.join(rec['morphs'])}")
    print("=" * 60 + "\n")


def main():
    args = parse_arguments()

    morpheme_pos_lookup = load_morpheme_pos_lookup(args.morpheme_pos_tsv)
    single_reading_words, tone_only_words, split_words = analyze_and_group_words(
        args.tsv, morpheme_pos_lookup
    )

    # Always generate the two review TSV files requested
    export_review_files(args.output_dir, tone_only_words, split_words)

    if args.dry_run:
        print("\n[DRY RUN MODE]")
        print(f"Review files generated in: {args.output_dir}")
        print(f"Tone-only multi-pinyin words preserved: {len(tone_only_words):,}")
        print(f"Ambiguous words to split in Neo4j:      {len(split_words):,}")
        child_count = sum(len(w['children']) for w in split_words)
        print(f"Child nodes to create in Neo4j:         {child_count:,}")
        print("\nDry run completed successfully. No changes made to Neo4j.")
        return

    # Connect to Neo4j and execute live updates
    print(f"\nConnecting to Neo4j at: {args.uri} (user: {args.user})...")
    driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
    driver.verify_connectivity()
    print("Connected to Neo4j successfully!")

    try:
        migrate_constraints(driver, args.database)
        update_standard_and_tone_words(driver, args.database, single_reading_words + tone_only_words)
        execute_word_splits(driver, args.database, split_words)
        connect_ambiguous_and_child_words_to_morphemes(driver, args.database, split_words, args.tsv)
        verify_graph_state(driver, args.database)
    finally:
        driver.close()
        print("Neo4j driver connection closed.")


if __name__ == "__main__":
    main()
