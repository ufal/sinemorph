#!/usr/bin/env python3
"""
Import Sinemorph 0.6 Headwords into Neo4j
-----------------------------------------
Loads every headword from sinemorph-0.6.tsv into Neo4j as a :Word node.

Node properties:
  - headword: string (unique identifier)
  - node_type: 'word'
  - pinyin: string (Pinyin readings, e.g. 'de5 / di1 / di4 / di2')
  - freq_ppm: float (Corpus frequency in parts per million)
  - main_pos: string (Primary Part of Speech tag)
  - pos_distrib: string (POS distribution breakdown)
  - ambiguous_construction: boolean (true for ambiguous 3-char compounds and all 4/5-char words; false for 1/2-char and resolved 3-char words)

Usage:
  # Dry run (test file parsing without Neo4j connection):
  python neo4j/import_words.py --dry-run

  # Connect with CLI credentials:
  python neo4j/import_words.py --uri bolt://localhost:7687 --user neo4j --password secret

  # Connect using environment variables (.env):
  python neo4j/import_words.py
"""

import os
import sys
import time
import argparse
import pandas as pd
from typing import List, Dict, Any, Set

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

    # 1. Look in root directory as sinemorph-0.6.tsv
    root_tsv = os.path.join(repo_root, "sinemorph-0.6.tsv")
    if os.path.exists(root_tsv):
        return root_tsv

    # 2. Fallback to pinyin_extraction/output/sinemorph_0.6_final.tsv
    pinyin_tsv = os.path.join(repo_root, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")
    if os.path.exists(pinyin_tsv):
        return pinyin_tsv

    return root_tsv


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import Sinemorph 0.6 headwords into Neo4j as :Word nodes."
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
        "--label",
        default="word",
        help="Primary node label for the headwords (default: 'word')"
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
        help="Delete all existing nodes with the target label before importing"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read and parse the dataset without connecting to Neo4j"
    )
    return parser.parse_args()


def load_resolved_3char_set() -> Set[str]:
    """Loads 3-character compounds that have unambiguous base derivations."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    deriv_path = os.path.join(current_dir, "output", "word_base_derivations.tsv")
    resolved = set()
    if os.path.exists(deriv_path):
        import csv
        with open(deriv_path, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                hw = r.get("compound_headword", "").strip()
                if len(hw) == 3:
                    resolved.add(hw)
    return resolved


def load_dataset(tsv_path: str) -> List[Dict[str, Any]]:
    """Loads and formats sinemorph TSV data for Neo4j ingestion."""
    if not os.path.exists(tsv_path):
        raise FileNotFoundError(f"Input dataset not found at: {tsv_path}")

    print(f"Reading dataset: {tsv_path}")
    df = pd.read_csv(tsv_path, sep="\t", dtype=str, keep_default_na=False)

    # Support both 'pinyin' and 'pronunc' column names from TSV
    pinyin_col = "pinyin" if "pinyin" in df.columns else ("pronunc" if "pronunc" in df.columns else None)
    required_cols = {"headword", "freq_ppm", "main_pos", "pos_distrib"}
    if not pinyin_col:
        required_cols.add("pinyin/pronunc")
    missing = required_cols - set(df.columns)
    if missing:
        raise ValueError(f"TSV is missing required columns: {missing}")

    resolved_3char = load_resolved_3char_set()
    if resolved_3char:
        print(f"Loaded {len(resolved_3char):,} resolved 3-character compounds for construction classification.")

    records = []
    for _, row in df.iterrows():
        hw = row["headword"].strip()
        if not hw:
            continue

        # Exclude syntactic phrases ending with question particle 吗 / 嗎 (e.g. 不是吗, 不香吗, 约吗)
        if len(hw) > 1 and (hw.endswith('吗') or hw.endswith('嗎')):
            py_str = row[pinyin_col].strip() if pinyin_col else ""
            if any(part.endswith('ma5') or part.endswith(' ma') for part in py_str.split(' / ')):
                continue

        try:
            freq = float(row["freq_ppm"]) if row["freq_ppm"].strip() else 0.0
        except ValueError:
            freq = 0.0

        L = len(hw)
        if L in (1, 2):
            is_ambig = False
        elif L == 3:
            is_ambig = (hw not in resolved_3char)
        elif L in (4, 5):
            is_ambig = True
        else:
            is_ambig = True

        records.append({
            "headword": hw,
            "pinyin": row[pinyin_col].strip(),
            "freq_ppm": freq,
            "main_pos": row["main_pos"].strip(),
            "pos_distrib": row["pos_distrib"].strip(),
            "ambiguous_construction": is_ambig
        })

    print(f"Loaded {len(records):,} valid headword records.")
    return records


def setup_schema(driver: Driver, database: str, label: str):
    """Ensures index on headword property for fast lookups and indexing."""
    print(f"Ensuring index on (:{label} {{headword}})...")
    with driver.session(database=database) as session:
        try:
            session.run("CREATE INDEX index_word_headword IF NOT EXISTS FOR (n:word) ON (n.headword)")
        except Exception as e:
            print(f"  Note: Schema index creation skipped ({e}). Proceeding...")


def clear_existing_nodes(driver: Driver, database: str, label: str):
    """Optionally removes existing nodes with target label in batches."""
    print(f"Clearing existing nodes with label :{label}...")
    cypher_delete = f"""
    MATCH (n:{label})
    WITH n LIMIT 10000
    DETACH DELETE n
    RETURN count(n) AS deleted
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
    print(f"Cleared {total_deleted:,} existing :{label} nodes.")


def batch_import(
    driver: Driver,
    database: str,
    label: str,
    records: List[Dict[str, Any]],
    batch_size: int
):
    """Imports headwords in batches using UNWIND and MERGE."""
    cypher_merge = f"""
    UNWIND $batch AS item
    CALL (item) {{
        OPTIONAL MATCH (cand:{label})
        WHERE cand.headword = item.headword
          AND (cand.is_ambiguous = true OR (cand.is_ambiguous = false AND cand.pos_weight IS NULL AND NOT ()-[:word_ambiguity]->(cand)))
        WITH item, cand
        CALL (item, cand) {{
            WITH item, cand
            WHERE cand IS NOT NULL
            RETURN cand AS w
            UNION
            WITH item, cand
            WHERE cand IS NULL
            CREATE (new_w:{label} {{headword: item.headword, is_ambiguous: false}})
            RETURN new_w AS w
        }}
        RETURN w
    }}
    SET w.freq_ppm = item.freq_ppm,
        w.pos_distrib = item.pos_distrib,
        w.ambiguous_construction = item.ambiguous_construction
    WITH w, item
    WHERE w.is_ambiguous = false OR w.is_ambiguous IS NULL
    SET w.pinyin = item.pinyin,
        w.main_pos = item.main_pos,
        w.word_id = coalesce(w.word_id, item.headword + '_' + item.pinyin)
    """

    total = len(records)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"\nStarting ingestion into database '{database}' ({total:,} nodes across {num_batches} batches)...")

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
                f"{imported_count:7,d}/{total:,} nodes ({pct:5.1f}%) | "
                f"{dt:.2f}s ({rate:5.0f} nodes/s)",
                end="\r",
                flush=True
            )

    total_time = time.time() - start_time
    avg_rate = total / total_time if total_time > 0 else 0
    print(f"\n\nIngestion completed in {total_time:.2f} seconds (average: {avg_rate:.0f} nodes/sec).")


def verify_import(driver: Driver, database: str, label: str, expected_count: int):
    """Audits the imported nodes in Neo4j."""
    print("\n--- Neo4j Node Audit ---")
    with driver.session(database=database) as session:
        result = session.run(f"MATCH (n:{label}) RETURN count(n) AS total")
        total = result.single()["total"]
        print(f"Total :{label} nodes: {total:,} (Expected: {expected_count:,})")

        res_amb = session.run(f"MATCH (n:{label}) WHERE n.ambiguous_construction IS NOT NULL RETURN n.ambiguous_construction AS ambig, count(n) AS cnt ORDER BY ambig DESC")
        print("\nAmbiguous Construction breakdown in graph:")
        for r in res_amb:
            print(f"  ambiguous_construction = {str(r['ambig']):<5}: {r['cnt']:,} nodes")

        result = session.run(f"MATCH (n:{label}) WHERE n.headword = '中国' RETURN n LIMIT 1")
        record = result.single()
        if record:
            node = dict(record["n"])
            print("\nSample node ('中国'):")
            for k, v in node.items():
                print(f"  {k}: {repr(v)}")


def main():
    args = parse_arguments()

    records = load_dataset(args.tsv)

    if args.dry_run:
        from collections import Counter
        stats_len = Counter(len(r["headword"]) for r in records)
        amb_len = Counter(len(r["headword"]) for r in records if r["ambiguous_construction"])
        tot_amb = sum(amb_len.values())
        tot_words = len(records)

        print("\n[DRY RUN MODE]")
        print(f"Source TSV: {args.tsv}")
        print(f"Total records parsed: {len(records):,}")
        print(f"Target Label: :{args.label}")
        print(f"Batch Size: {args.batch_size}")

        print("\nAmbiguous Construction Breakdown:")
        for L in sorted(stats_len.keys()):
            cnt = stats_len[L]
            amb = amb_len[L]
            print(f"  Length {L}: Total={cnt:>6,d} | Ambiguous (true)={amb:>6,d} ({amb/cnt*100:5.1f}%) | Non-ambiguous (false)={cnt-amb:>6,d}")
        print(f"Grand Total: {tot_words:,} words (ambiguous: {tot_amb:,}, non-ambiguous: {tot_words - tot_amb:,})")

        print("\nSample Record (first 2 records):")
        for r in records[:2]:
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
        print("\nTips:")
        print("  1. Ensure your Neo4j instance is running.")
        print("  2. Provide connection arguments, e.g.:")
        print("     python neo4j/import_words.py --uri bolt://localhost:7687 --user neo4j --password your_password")
        print("  3. Or set environment variables in .env (NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)")
        sys.exit(1)

    try:
        setup_schema(driver, args.database, args.label)

        if args.clear:
            clear_existing_nodes(driver, args.database, args.label)

        batch_import(driver, args.database, args.label, records, args.batch_size)
        verify_import(driver, args.database, args.label, len(records))

    finally:
        driver.close()
        print("\nNeo4j driver connection closed.")


if __name__ == "__main__":
    main()
