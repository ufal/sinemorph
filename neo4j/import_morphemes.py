#!/usr/bin/env python3
"""
Import Morpheme Nodes into Neo4j
---------------------------------
Extracts unique character-syllable morphemes from sinemorph-0.6.tsv and imports
them as :morpheme nodes in Neo4j.

Node properties:
  - morpheme_id: string (unique identifier, e.g. '中_Zhong1', '行_hang2')
  - morph: string (single Chinese character, e.g. '中', '行')
  - pinyin: string (associated Pinyin syllable, capitalization preserved)
  - is_proper_name: boolean (True if syllable/word is capitalized or PROPN)

Usage:
  # Dry run (test extraction without Neo4j connection):
  python neo4j/import_morphemes.py --dry-run

  # Import into Neo4j:
  python neo4j/import_morphemes.py
"""

import os
import sys
import time
import argparse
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
        description="Extract and import character-syllable :morpheme nodes into Neo4j."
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
        default=2000,
        help="Number of records to insert per Cypher transaction batch (default: 2000)"
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Delete all existing :morpheme nodes before importing"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse dataset and print morpheme stats without connecting to Neo4j"
    )
    return parser.parse_args()


def extract_morphemes(tsv_path: str) -> List[Dict[str, Any]]:
    """Extracts unique (morph, pinyin) pairs from the dataset."""
    if not os.path.exists(tsv_path):
        raise FileNotFoundError(f"Dataset not found at: {tsv_path}")

    print(f"Reading dataset: {tsv_path}")
    df = pd.read_csv(tsv_path, sep="\t", dtype=str, keep_default_na=False)

    pinyin_col = "pinyin" if "pinyin" in df.columns else ("pronunc" if "pronunc" in df.columns else None)
    if not pinyin_col:
        raise ValueError("TSV is missing required 'pinyin' or 'pronunc' column.")

    morpheme_dict: Dict[str, Dict[str, Any]] = {}

    for _, row in df.iterrows():
        hw = row["headword"].strip()
        pron = row[pinyin_col].strip()
        is_propn = row.get("main_pos", "").strip() == "PROPN"
        if not hw or not pron:
            continue

        L = len(hw)
        for rd in pron.split(" / "):
            syls = rd.strip().split()
            if len(syls) == L:
                for c, s in zip(hw, syls):
                    m_id = f"{c}_{s}"
                    is_proper = s[0].isupper() or is_propn
                    if m_id not in morpheme_dict:
                        morpheme_dict[m_id] = {
                            "morpheme_id": m_id,
                            "morph": c,
                            "pinyin": s,
                            "is_proper_name": is_proper
                        }
                    elif is_proper and not morpheme_dict[m_id]["is_proper_name"]:
                        morpheme_dict[m_id]["is_proper_name"] = True
            elif L == 1:
                # Metric character ligature or multi-syllable single character
                s = rd.strip()
                m_id = f"{hw}_{s}"
                is_proper = s[0].isupper() or is_propn
                if m_id not in morpheme_dict:
                    morpheme_dict[m_id] = {
                        "morpheme_id": m_id,
                        "morph": hw,
                        "pinyin": s,
                        "is_proper_name": is_proper
                    }

    records = list(morpheme_dict.values())
    unique_morphs = len(set(r["morph"] for r in records))
    print(f"Extracted {len(records):,} unique :morpheme pairs across {unique_morphs:,} distinct characters.")
    return records


def setup_schema(driver: Driver, database: str):
    """Ensures unique constraint on morpheme_id for fast lookups and indexing."""
    cypher_constraint = """
    CREATE CONSTRAINT constraint_morpheme_id IF NOT EXISTS
    FOR (m:morpheme)
    REQUIRE m.morpheme_id IS UNIQUE
    """
    print("Ensuring unique constraint on (:morpheme {morpheme_id})...")
    with driver.session(database=database) as session:
        session.run(cypher_constraint)


def clear_existing_morphemes(driver: Driver, database: str):
    """Removes existing :morpheme nodes and their relationships in batches."""
    print("Clearing existing :morpheme nodes...")
    cypher_delete = """
    MATCH (m:morpheme)
    WITH m LIMIT 10000
    DETACH DELETE m
    RETURN count(m) AS deleted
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
    print(f"Cleared {total_deleted:,} existing :morpheme nodes.")


def batch_import_morphemes(
    driver: Driver,
    database: str,
    records: List[Dict[str, Any]],
    batch_size: int
):
    """Imports morpheme nodes using UNWIND and MERGE."""
    cypher_merge = """
    UNWIND $batch AS item
    MERGE (m:morpheme {morpheme_id: item.morpheme_id})
    SET m.morph = item.morph,
        m.pinyin = item.pinyin,
        m.is_proper_name = item.is_proper_name
    """

    total = len(records)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"\nStarting ingestion of :morpheme nodes into '{database}' ({total:,} nodes across {num_batches} batches)...")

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
                f"{imported_count:7,d}/{total:,} morphemes ({pct:5.1f}%) | "
                f"{dt:.2f}s ({rate:5.0f} nodes/s)",
                end="\r",
                flush=True
            )

    total_time = time.time() - start_time
    avg_rate = total / total_time if total_time > 0 else 0
    print(f"\n\nIngestion completed in {total_time:.2f} seconds (average: {avg_rate:.0f} nodes/sec).")


def verify_morphemes(driver: Driver, database: str, expected_count: int):
    """Audits the imported morpheme nodes in Neo4j."""
    print("\n--- Neo4j Morpheme Audit ---")
    with driver.session(database=database) as session:
        result = session.run("MATCH (m:morpheme) RETURN count(m) AS total")
        total = result.single()["total"]
        print(f"Total :morpheme nodes: {total:,} (Expected: {expected_count:,})")

        # Proper names count
        result = session.run("MATCH (m:morpheme) WHERE m.is_proper_name = true RETURN count(m) AS prop_count")
        prop_count = result.single()["prop_count"]
        print(f"Proper Name :morpheme nodes: {prop_count:,}")

        # Samples
        result = session.run("""
        MATCH (m:morpheme)
        WHERE m.morph IN ['中', '行', '国']
        RETURN m.morpheme_id AS id, m.morph AS morph, m.pinyin AS pinyin, m.is_proper_name AS prop
        ORDER BY m.morph, m.pinyin
        """)
        print("\nSample morpheme nodes:")
        for rec in result:
            print(f"  - id: {rec['id']:<14} | morph: {rec['morph']} | pinyin: {rec['pinyin']:<8} | is_proper_name: {rec['prop']}")


def main():
    args = parse_arguments()

    records = extract_morphemes(args.tsv)

    if args.dry_run:
        print("\n[DRY RUN MODE]")
        print(f"Source TSV: {args.tsv}")
        print(f"Total :morpheme nodes to create: {len(records):,}")
        proper_count = sum(1 for r in records if r["is_proper_name"])
        print(f"Proper Name morphemes: {proper_count:,}")
        print("\nSample Morpheme Records (first 5):")
        for r in records[:5]:
            print(" ", r)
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
        setup_schema(driver, args.database)

        if args.clear:
            clear_existing_morphemes(driver, args.database)

        batch_import_morphemes(driver, args.database, records, args.batch_size)
        verify_morphemes(driver, args.database, len(records))

    finally:
        driver.close()
        print("\nNeo4j driver connection closed.")


if __name__ == "__main__":
    main()
