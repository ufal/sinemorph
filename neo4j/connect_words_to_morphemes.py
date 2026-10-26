#!/usr/bin/env python3
"""
Connect Word Nodes to Morpheme Nodes in Neo4j
---------------------------------------------
Iterates through all headwords in sinemorph-0.6.tsv, decomposes each word into its
constituent character-syllables, classifies each morpheme position according to
affixation rules with safeguards, and creates 'contains_morph' relationships in Neo4j:

  (:Word)-[:contains_morph {position: int, morpheme_type: str}]->(:morpheme)

Morpheme Types:
  - 'prefix': '第', '啊' (peeling forward from position 0)
  - 'suffix': '子', '儿', '头', '巴', '化', '性', '者', '了', '着', '过', '们', '门'
              (peeling backward from the end, with safeguard: position 0 is never a suffix)
  - 'infix':  '得', '不' (when occurring between other morphemes)
  - 'root':   Default for all stems and base morphemes

Usage:
  # Dry run (test extraction and rule classification without Neo4j connection):
  python neo4j/connect_words_to_morphemes.py --dry-run

  # Connect to Neo4j and create relationships:
  python neo4j/connect_words_to_morphemes.py
"""

import os
import sys
import re
import time
import argparse
from collections import Counter, defaultdict
import pandas as pd
from typing import List, Dict, Any, Tuple, Set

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


# Linguistic Affix inventories (centralized in affix_config, configurable via .env)
try:
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES
except ImportError:
    _neo4j_dir = os.path.dirname(os.path.abspath(__file__))
    if _neo4j_dir not in sys.path:
        sys.path.insert(0, _neo4j_dir)
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES


def get_default_tsv_path() -> str:
    current_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(current_dir)

    root_tsv = os.path.join(repo_root, "sinemorph-0.6.tsv")
    if os.path.exists(root_tsv):
        return root_tsv

    pinyin_tsv = os.path.join(repo_root, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")
    if os.path.exists(pinyin_tsv):
        return pinyin_tsv

    return root_tsv


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create [:contains_morph] edges between :Word and :morpheme nodes."
    )
    default_tsv = get_default_tsv_path()
    parser.add_argument(
        "--tsv",
        default=default_tsv,
        help=f"Path to sinemorph-0.6.tsv (default: {default_tsv})"
    )
    parser.add_argument(
        "--uri",
        default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        help="Neo4j connection URI (default: env NEO4J_URI or bolt://localhost:7687)"
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("NEO4J_USER", os.environ.get("NEO4J_USERNAME", "neo4j")),
        help="Neo4j username (default: env NEO4J_USER or 'neo4j')"
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("NEO4J_PASSWORD", ""),
        help="Neo4j password (default: env NEO4J_PASSWORD)"
    )
    parser.add_argument(
        "--database",
        default=os.environ.get("NEO4J_DATABASE", "neo4j"),
        help="Target database name (default: env NEO4J_DATABASE or 'neo4j')"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=2500,
        help="Number of edges to insert per Cypher transaction batch (default: 2500)"
    )
    parser.add_argument(
        "--clear-edges",
        action="store_true",
        help="Delete all existing [:contains_morph] relationships before importing"
    )
    parser.add_argument(
        "--word-label",
        default="word",
        help="Label of word nodes to connect (default: 'word')"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse dataset, classify affixes, and print stats without connecting to Neo4j"
    )
    return parser.parse_args()


def classify_morpheme_positions(headword: str) -> List[str]:
    """
    Classifies each character position of a headword into:
    'root', 'prefix', 'suffix', or 'infix'.
    
    Rules & Safeguards:
      1. Single-character words are always 'root'.
      2. Prefixes ('第', '啊'): peel forward from index 0 stopping before the last character.
      3. Suffixes (derivational + grammatical): peel backward from the last character
         stopping before index 0 (Safeguard: index 0 is NEVER a suffix, ensuring every
         word retains at least one root).
      4. Infixes ('得', '不'): if occurring between index 1 and len-2 and not yet marked as affix.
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
    # Safeguard: index 0 is excluded so words like 儿子, 头儿, 性子 keep their root at index 0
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


def get_base_syllable(syl: str) -> str:
    """Extracts base letter syllable(s) by removing tone digits 1-5."""
    words = syl.split()
    return ' '.join(re.sub(r'[1-5]', '', w).lower() for w in words)


def build_morpheme_lookup(df: pd.DataFrame, pinyin_col: str) -> Dict[Tuple[str, str], str]:
    """Maps each (character, raw_syllable) to its base-grouped morpheme_id."""
    char_base_groups = defaultdict(lambda: defaultdict(set))
    for _, row in df.iterrows():
        hw = row["headword"].strip()
        pron = row[pinyin_col].strip()
        if not hw or not pron:
            continue
        L = len(hw)
        for rd in pron.split(" / "):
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


def extract_relationships(tsv_path: str) -> List[Dict[str, Any]]:
    """Extracts all unique (word, morpheme_id, position, morpheme_type) edges."""
    if not os.path.exists(tsv_path):
        raise FileNotFoundError(f"Dataset not found at: {tsv_path}")

    print(f"Reading dataset: {tsv_path}")
    df = pd.read_csv(tsv_path, sep="\t", dtype=str, keep_default_na=False)

    pinyin_col = "pinyin" if "pinyin" in df.columns else ("pronunc" if "pronunc" in df.columns else None)
    if not pinyin_col:
        raise ValueError("TSV is missing required 'pinyin' or 'pronunc' column.")

    print("Building morpheme lookup table...")
    morpheme_lookup = build_morpheme_lookup(df, pinyin_col)

    edge_set: Set[Tuple[str, str, int, str]] = set()

    for _, row in df.iterrows():
        hw = row["headword"].strip()
        pron = row[pinyin_col].strip()
        if not hw or not pron:
            continue

        L = len(hw)
        types = classify_morpheme_positions(hw)

        for rd in pron.split(" / "):
            syls = rd.strip().split()
            if len(syls) == L:
                for pos in range(L):
                    c = hw[pos]
                    s = syls[pos]
                    m_id = morpheme_lookup[(c, s)]
                    m_type = types[pos]
                    edge_set.add((hw, m_id, pos, m_type))
            elif L == 1:
                # Multi-syllable single character / metric ligature
                s = rd.strip()
                m_id = morpheme_lookup[(hw, s)]
                edge_set.add((hw, m_id, 0, "root"))

    records = [
        {
            "headword": e[0],
            "morpheme_id": e[1],
            "position": e[2],
            "morpheme_type": e[3]
        }
        for e in edge_set
    ]
    print(f"Extracted {len(records):,} unique [:contains_morph] edges.")
    return records


def clear_existing_edges(driver: Driver, database: str):
    """Deletes existing [:contains_morph] relationships in batches."""
    print("Clearing existing [:contains_morph] relationships...")
    cypher_delete = """
    MATCH ()-[r:contains_morph]->()
    WITH r LIMIT 10000
    DELETE r
    RETURN count(r) AS deleted
    """
    total_deleted = 0
    with driver.session(database=database) as session:
        while True:
            result = session.run(cypher_delete)
            record = result.single()
            deleted = record["deleted"] if record else 0
            total_deleted += deleted
            if deleted == 0:
                break
    print(f"Cleared {total_deleted:,} existing [:contains_morph] relationships.")


def batch_import_edges(
    driver: Driver,
    database: str,
    word_label: str,
    records: List[Dict[str, Any]],
    batch_size: int
):
    """Imports [:contains_morph] relationships using UNWIND and MERGE."""
    cypher_merge = f"""
    UNWIND $batch AS item
    MATCH (w:{word_label} {{headword: item.headword}})
    MATCH (m:morpheme {{morpheme_id: item.morpheme_id}})
    MERGE (w)-[r:contains_morph {{position: item.position}}]->(m)
    SET r.morpheme_type = item.morpheme_type
    """

    total = len(records)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"\nStarting ingestion of [:contains_morph] relationships into '{database}' ({total:,} edges across {num_batches} batches)...")

    start_time = time.time()
    imported_count = 0

    with driver.session(database=database) as session:
        for i in range(0, total, batch_size):
            batch = records[i:i + batch_size]
            batch_num = (i // batch_size) + 1

            t0 = time.time()
            session.run(cypher_merge, batch=batch)
            dt = time.time() - t0

            imported_count += len(batch)
            pct = (imported_count / total) * 100
            rate = len(batch) / dt if dt > 0 else 0

            print(
                f"  Batch {batch_num:3d}/{num_batches} | "
                f"{imported_count:7,d}/{total:,} edges ({pct:5.1f}%) | "
                f"{dt:.2f}s ({rate:5.0f} edges/s)",
                end="\r",
                flush=True
            )

    total_time = time.time() - start_time
    avg_rate = total / total_time if total_time > 0 else 0
    print(f"\n\nRelationship ingestion completed in {total_time:.2f} seconds (average: {avg_rate:.0f} edges/sec).")


def verify_relationships(driver: Driver, database: str, word_label: str, expected_count: int):
    """Audits the created [:contains_morph] edges in Neo4j."""
    print("\n--- Neo4j Relationship Audit ---")
    with driver.session(database=database) as session:
        result = session.run("MATCH ()-[r:contains_morph]->() RETURN count(r) AS total")
        total = result.single()["total"]
        print(f"Total [:contains_morph] edges: {total:,} (Expected: {expected_count:,})")

        # Distribution by morpheme_type
        result = session.run("""
        MATCH ()-[r:contains_morph]->()
        RETURN r.morpheme_type AS type, count(r) AS count
        ORDER BY count DESC
        """)
        print("\nEdge count by morpheme_type:")
        for rec in result:
            print(f"  {rec['type']:<10}: {rec['count']:,}")

        # Sample compound word with affixes (e.g. 人性化)
        result = session.run(f"""
        MATCH (w:{word_label} {{headword: '人性化'}})-[r:contains_morph]->(m:morpheme)
        RETURN w.headword AS word, r.position AS pos, r.morpheme_type AS type, m.morph AS morph, m.pinyin AS pinyin
        ORDER BY r.position
        """)
        print("\nSample decomposition for '人性化' (humanization):")
        for rec in result:
            print(f"  Pos {rec['pos']}: morph='{rec['morph']}' ({rec['pinyin']:<6}) -> morpheme_type='{rec['type']}'")

        # Sample word with infix (e.g. 吃不消)
        result = session.run(f"""
        MATCH (w:{word_label} {{headword: '吃不消'}})-[r:contains_morph]->(m:morpheme)
        RETURN w.headword AS word, r.position AS pos, r.morpheme_type AS type, m.morph AS morph, m.pinyin AS pinyin
        ORDER BY r.position
        """)
        print("\nSample decomposition for '吃不消' (cannot bear):")
        for rec in result:
            print(f"  Pos {rec['pos']}: morph='{rec['morph']}' ({rec['pinyin']:<6}) -> morpheme_type='{rec['type']}'")


def main():
    args = parse_arguments()

    records = extract_relationships(args.tsv)

    if args.dry_run:
        print("\n[DRY RUN MODE]")
        print(f"Source TSV: {args.tsv}")
        print(f"Target Word Label: :{args.word_label}")
        print(f"Total [:contains_morph] edges: {len(records):,}")
        type_counts = Counter(r["morpheme_type"] for r in records)
        print("\nDistribution by morpheme_type:")
        for t, cnt in type_counts.most_common():
            print(f"  {t:<10}: {cnt:,} ({cnt/len(records)*100:.2f}%)")

        print("\nSamples with affixes:")
        for r in records:
            if r["morpheme_type"] == "infix":
                print("  Infix sample: ", r)
                break
        for r in records:
            if r["morpheme_type"] == "prefix":
                print("  Prefix sample:", r)
                break
        for r in records:
            if r["morpheme_type"] == "suffix":
                print("  Suffix sample:", r)
                break
        print("\nDry run completed successfully. No changes made to Neo4j.")
        return

    if not args.password:
        print("\nWarning: No password provided via --password or NEO4J_PASSWORD env variable.")

    print(f"\nConnecting to Neo4j at: {args.uri} (user: {args.user})...")
    try:
        driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
        driver.verify_connectivity()
        print("Connected to Neo4j successfully!")
    except Exception as e:
        print(f"\nError: Failed to connect to Neo4j at {args.uri}: {e}")
        sys.exit(1)

    try:
        if args.clear_edges:
            clear_existing_edges(driver, args.database)

        batch_import_edges(driver, args.database, args.word_label, records, args.batch_size)
        verify_relationships(driver, args.database, args.word_label, len(records))

    finally:
        driver.close()
        print("\nNeo4j driver connection closed.")


if __name__ == "__main__":
    main()
