#!/usr/bin/env python3
"""
Export Sinemorph Neo4j Graph to CSV (Standard Cypher, No APOC Required)
----------------------------------------------------------------------
Exports all :word nodes, :morpheme nodes, and relationships from Neo4j using
standard Cypher MATCH queries (compatible with read/publisher accounts such as
UFAL on Neo4j AuraDB where APOC/admin procedures are restricted).

Outputs (written to --out-dir, default: neo4j/output/csv_export):
  - words.csv          All :word nodes
  - morphemes.csv      All :morpheme nodes
  - relationships.csv  All directed edges with source/target IDs, type, and JSON properties

Usage:
  # Test connection, permissions, and sample rows without writing files:
  python neo4j/export_csv.py --test

  # Full export using neo4j/.env credentials:
  python neo4j/export_csv.py

  # Full export with explicit credentials and output directory:
  python neo4j/export_csv.py --uri neo4j+s://<id>.databases.neo4j.io --user UFAL --password <pw> --out-dir ./sinemorph_csv
"""

import argparse
import csv
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

from neo4j import GraphDatabase

try:
    from dotenv import load_dotenv

    _current_dir = os.path.dirname(os.path.abspath(__file__))
    _repo_root = os.path.dirname(_current_dir)
    for _env_path in [
        os.path.join(_current_dir, ".env"),
        os.path.join(_repo_root, ".env"),
    ]:
        if os.path.exists(_env_path):
            load_dotenv(_env_path)
            break
except ImportError:
    pass


WORDS_QUERY = """
MATCH (w:word)
RETURN
    w.word_id AS word_id,
    w.headword AS headword,
    w.pinyin AS pinyin,
    w.main_pos AS main_pos,
    w.pos_distrib AS pos_distrib,
    w.freq_ppm AS freq_ppm,
    w.is_ambiguous AS is_ambiguous,
    w.ambiguous_construction AS ambiguous_construction
"""

MORPHEMES_QUERY = """
MATCH (m:morpheme)
RETURN
    m.morpheme_id AS morpheme_id,
    m.morph AS morph,
    m.pinyin AS pinyin,
    m.is_ambiguous AS is_ambiguous,
    m.is_bound AS is_bound,
    m.bound_type AS bound_type,
    m.char_length AS char_length
"""

RELATIONSHIPS_QUERY = """
MATCH (a)-[r]->(b)
RETURN
    head(labels(a)) AS source_label,
    coalesce(a.word_id, a.morpheme_id) AS source_id,
    type(r) AS rel_type,
    head(labels(b)) AS target_label,
    coalesce(b.word_id, b.morpheme_id) AS target_id,
    properties(r) AS props
"""


def run_test(driver, database: str) -> None:
    """Verify connection, counts, and sample rows without writing files."""
    print(f"Testing connection to database '{database}'...")
    with driver.session(database=database) as session:
        print("\nNode counts:")
        for r in session.run("MATCH (n) RETURN labels(n) AS labels, count(n) AS cnt"):
            print(f"  {r['labels']}: {r['cnt']:,}")

        print("\nRelationship counts:")
        for r in session.run("MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS cnt ORDER BY cnt DESC"):
            print(f"  {r['rel_type']}: {r['cnt']:,}")

        print("\nSample :word rows (LIMIT 3):")
        for r in session.run(WORDS_QUERY + " LIMIT 3"):
            print(" ", dict(r))

        print("\nSample :morpheme rows (LIMIT 3):")
        for r in session.run(MORPHEMES_QUERY + " LIMIT 3"):
            print(" ", dict(r))

        print("\nSample relationship rows (LIMIT 3):")
        for r in session.run(RELATIONSHIPS_QUERY + " LIMIT 3"):
            print(" ", dict(r))

    print("\nTest succeeded! No files were written.")


def export_query_to_csv(
    session,
    query: str,
    out_path: str,
    headers: List[str],
    row_mapper,
    label: str,
) -> int:
    """Stream a Cypher query directly into a UTF-8 CSV file."""
    t0 = time.time()
    count = 0
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for record in session.run(query):
            writer.writerow(row_mapper(record))
            count += 1
            if count % 50000 == 0:
                print(f"  [{label}] exported {count:,} rows...", flush=True)
    elapsed = time.time() - t0
    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"  [{label}] done: {count:,} rows ({size_mb:.2f} MB) -> {out_path} ({elapsed:.1f}s)")
    return count


def run_export(driver, database: str, out_dir: str) -> None:
    """Export all words, morphemes, and relationships to CSV files."""
    os.makedirs(out_dir, exist_ok=True)
    print(f"Exporting Neo4j database '{database}' to '{out_dir}'...")

    with driver.session(database=database) as session:
        export_query_to_csv(
            session,
            WORDS_QUERY,
            os.path.join(out_dir, "words.csv"),
            [
                "word_id",
                "headword",
                "pinyin",
                "main_pos",
                "pos_distrib",
                "freq_ppm",
                "is_ambiguous",
                "ambiguous_construction",
            ],
            lambda r: [
                r["word_id"],
                r["headword"],
                r["pinyin"],
                r["main_pos"],
                r["pos_distrib"],
                r["freq_ppm"],
                r["is_ambiguous"],
                r["ambiguous_construction"],
            ],
            "words",
        )

        export_query_to_csv(
            session,
            MORPHEMES_QUERY,
            os.path.join(out_dir, "morphemes.csv"),
            [
                "morpheme_id",
                "morph",
                "pinyin",
                "is_ambiguous",
                "is_bound",
                "bound_type",
                "char_length",
            ],
            lambda r: [
                r["morpheme_id"],
                r["morph"],
                r["pinyin"],
                r["is_ambiguous"],
                r["is_bound"],
                r["bound_type"],
                r["char_length"],
            ],
            "morphemes",
        )

        export_query_to_csv(
            session,
            RELATIONSHIPS_QUERY,
            os.path.join(out_dir, "relationships.csv"),
            [
                "source_label",
                "source_id",
                "rel_type",
                "target_label",
                "target_id",
                "properties_json",
            ],
            lambda r: [
                r["source_label"],
                r["source_id"],
                r["rel_type"],
                r["target_label"],
                r["target_id"],
                json.dumps(r["props"], ensure_ascii=False) if r["props"] else "{}",
            ],
            "relationships",
        )

    print("\nAll exports complete.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export Sinemorph Neo4j graph to CSV using standard Cypher (no APOC)."
    )
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI"), help="Neo4j URI")
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER"), help="Neo4j username")
    parser.add_argument("--password", default=os.environ.get("NEO4J_PASSWORD"), help="Neo4j password")
    parser.add_argument(
        "--database",
        default=os.environ.get("NEO4J_DATABASE", "neo4j"),
        help="Neo4j database name (default: neo4j)",
    )
    parser.add_argument(
        "--out-dir",
        default=os.path.join("neo4j", "output", "csv_export"),
        help="Output directory for CSV files (default: neo4j/output/csv_export)",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Test connection, counts, and sample rows without writing any CSV files",
    )
    args = parser.parse_args()

    missing = [name for name, val in [("--uri", args.uri), ("--user", args.user), ("--password", args.password)] if not val]
    if missing:
        print(f"Error: missing required connection settings: {', '.join(missing)}", file=sys.stderr)
        print("Provide them via CLI flags or neo4j/.env", file=sys.stderr)
        return 1

    driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
    try:
        driver.verify_connectivity()
        if args.test:
            run_test(driver, args.database)
        else:
            run_export(driver, args.database, args.out_dir)
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
