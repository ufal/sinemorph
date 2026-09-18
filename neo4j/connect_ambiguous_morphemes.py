#!/usr/bin/env python3
"""
Module 3: Connect Ambiguous Morphemes into Umbrella Parent Nodes
-----------------------------------------------------------------
Identifies all characters ('morph') with multiple distinct Pinyin readings in Neo4j,
creates an umbrella parent :morpheme node with pinyin='#AMBIGUOUS', and links all
specific pronunciation variants via 'morph_ambiguity' relationships:

  (:morpheme {morph: '行', pinyin: '#AMBIGUOUS'})-[:morph_ambiguity]->(:morpheme {morph: '行', pinyin: 'hang2'})
  (:morpheme {morph: '行', pinyin: '#AMBIGUOUS'})-[:morph_ambiguity]->(:morpheme {morph: '行', pinyin: 'xing2'})

Umbrella Node properties:
  - morpheme_id: '{morph}_#AMBIGUOUS' (e.g. '行_#AMBIGUOUS')
  - morph: Character string (e.g. '行')
  - pinyin: '#AMBIGUOUS'
  - is_ambiguous: True
  - is_proper_name: False

Usage:
  # Dry run (inspect polyphonic characters without modifying Neo4j):
  python neo4j/connect_ambiguous_morphemes.py --dry-run

  # Connect ambiguous morphemes in Neo4j:
  python neo4j/connect_ambiguous_morphemes.py
"""

import os
import sys
import time
import argparse
from typing import Dict, Any, List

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


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Connect polyphonic :morpheme nodes to umbrella '#AMBIGUOUS' parent nodes."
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
        "--clear",
        action="store_true",
        help="Delete existing umbrella nodes and [:morph_ambiguity] relationships before re-creating"
    )
    parser.add_argument(
        "--child-to-parent",
        action="store_true",
        help="Direct edge from specific morpheme to ambiguous parent instead of parent to child"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Query and print polyphonic statistics without creating nodes/edges in Neo4j"
    )
    return parser.parse_args()


def clear_ambiguity_structures(driver: Driver, database: str):
    """Deletes existing [:morph_ambiguity] edges and #AMBIGUOUS parent nodes."""
    print("Clearing existing [:morph_ambiguity] relationships and umbrella nodes...")
    cypher_clear = """
    MATCH (m:morpheme {pinyin: '#AMBIGUOUS'})
    DETACH DELETE m
    """
    with driver.session(database=database) as session:
        result = session.run(cypher_clear)
        summary = result.consume()
        deleted_nodes = summary.counters.nodes_deleted
        deleted_rels = summary.counters.relationships_deleted
        print(f"Cleared {deleted_nodes:,} umbrella nodes and {deleted_rels:,} [:morph_ambiguity] edges.")


def analyze_ambiguity(driver: Driver, database: str) -> List[Dict[str, Any]]:
    """Identifies all polyphonic characters and their pronunciations."""
    cypher_query = """
    MATCH (m:morpheme)
    WHERE m.pinyin <> '#AMBIGUOUS'
    WITH m.morph AS morph, collect(m) AS morpheme_nodes, collect(m.pinyin) AS pinyins, count(m) AS reading_count
    WHERE reading_count > 1
    RETURN morph, reading_count, pinyins, [node IN morpheme_nodes | node.morpheme_id] AS morpheme_ids
    ORDER BY reading_count DESC, morph ASC
    """
    with driver.session(database=database) as session:
        result = session.run(cypher_query)
        data = [dict(record) for record in result]
    return data


def create_umbrella_morphemes(
    driver: Driver,
    database: str,
    poly_data: List[Dict[str, Any]],
    child_to_parent: bool = False
):
    """Creates the #AMBIGUOUS parent nodes and [:morph_ambiguity] relationships in batches."""
    if child_to_parent:
        cypher_merge = """
        UNWIND $batch AS item
        MERGE (parent:morpheme {morpheme_id: item.morph + '_#AMBIGUOUS'})
        ON CREATE SET parent.morph = item.morph,
                      parent.pinyin = '#AMBIGUOUS',
                      parent.is_ambiguous = true,
                      parent.is_proper_name = false
        WITH parent, item
        UNWIND item.morpheme_ids AS child_id
        MATCH (child:morpheme {morpheme_id: child_id})
        MERGE (child)-[r:morph_ambiguity]->(parent)
        """
    else:
        cypher_merge = """
        UNWIND $batch AS item
        MERGE (parent:morpheme {morpheme_id: item.morph + '_#AMBIGUOUS'})
        ON CREATE SET parent.morph = item.morph,
                      parent.pinyin = '#AMBIGUOUS',
                      parent.is_ambiguous = true,
                      parent.is_proper_name = false
        WITH parent, item
        UNWIND item.morpheme_ids AS child_id
        MATCH (child:morpheme {morpheme_id: child_id})
        MERGE (parent)-[r:morph_ambiguity]->(child)
        """

    batch_size = 500
    total = len(poly_data)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"\nCreating {total:,} umbrella parent nodes and connecting them to child variants ({num_batches} batches)...")

    start_time = time.time()
    processed_count = 0

    with driver.session(database=database) as session:
        for i in range(0, total, batch_size):
            batch = poly_data[i:i + batch_size]
            batch_num = (i // batch_size) + 1

            t0 = time.time()
            session.run(cypher_merge, batch=batch)
            dt = time.time() - t0

            processed_count += len(batch)
            pct = (processed_count / total) * 100
            rate = len(batch) / dt if dt > 0 else 0

            print(
                f"  Batch {batch_num:2d}/{num_batches} | "
                f"{processed_count:5,d}/{total:,} umbrella morphs ({pct:5.1f}%) | "
                f"{dt:.2f}s ({rate:5.0f} morphs/s)",
                end="\r",
                flush=True
            )

    total_time = time.time() - start_time
    avg_rate = total / total_time if total_time > 0 else 0
    print(f"\n\nAmbiguity structure created in {total_time:.2f} seconds (average: {avg_rate:.0f} umbrella morphs/sec).")


def verify_ambiguity_structures(driver: Driver, database: str):
    """Audits the created umbrella nodes and relationships in Neo4j."""
    print("\n--- Neo4j Ambiguity Structure Audit ---")
    with driver.session(database=database) as session:
        # Total umbrella nodes
        result = session.run("MATCH (m:morpheme {pinyin: '#AMBIGUOUS'}) RETURN count(m) AS total")
        total_parents = result.single()["total"]
        print(f"Total umbrella (:morpheme {{pinyin: '#AMBIGUOUS'}}) nodes: {total_parents:,}")

        # Total relationships
        result = session.run("MATCH ()-[r:morph_ambiguity]->() RETURN count(r) AS total")
        total_rels = result.single()["total"]
        print(f"Total [:morph_ambiguity] relationships:                     {total_rels:,}")

        # Sample queries
        sample_chars = ['行', '和', '差', '得']
        result = session.run("""
        MATCH (parent:morpheme {pinyin: '#AMBIGUOUS'})-[r:morph_ambiguity]-(child:morpheme)
        WHERE parent.morph IN $chars
        RETURN parent.morph AS morph, count(child) AS num_readings, collect(child.pinyin) AS readings
        ORDER BY num_readings DESC
        """, chars=sample_chars)

        print("\nSample Umbrella Morpheme Subgraphs:")
        for rec in result:
            print(f"  Character '{rec['morph']}' (Umbrella ID: '{rec['morph']}_#AMBIGUOUS'):")
            print(f"    - {rec['num_readings']} readings connected: {', '.join(rec['readings'])}")


def main():
    args = parse_arguments()

    print(f"Connecting to Neo4j at: {args.uri} (user: {args.user})...")
    try:
        driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
        driver.verify_connectivity()
        print("Connected to Neo4j successfully!")
    except Exception as e:
        print(f"\nError: Failed to connect to Neo4j at {args.uri}: {e}")
        sys.exit(1)

    try:
        print("\nAnalyzing polyphonic characters in Neo4j...")
        poly_data = analyze_ambiguity(driver, args.database)
        total_poly_chars = len(poly_data)
        total_child_variants = sum(r["reading_count"] for r in poly_data)

        print(f"Found {total_poly_chars:,} polyphonic characters representing {total_child_variants:,} specific morpheme nodes.")

        if args.dry_run:
            print("\n[DRY RUN MODE]")
            print(f"Umbrella Nodes to Create:            {total_poly_chars:,}")
            print(f"[:morph_ambiguity] Edges to Create:  {total_child_variants:,}")
            print("\nTop 10 Polyphonic Characters:")
            for r in poly_data[:10]:
                print(f"  - '{r['morph']}': {r['reading_count']} readings -> {', '.join(r['pinyins'])}")
            print("\nDry run completed successfully. No changes made to Neo4j.")
            return

        if args.clear:
            clear_ambiguity_structures(driver, args.database)

        create_umbrella_morphemes(driver, args.database, poly_data, args.child_to_parent)
        verify_ambiguity_structures(driver, args.database)

    finally:
        driver.close()
        print("\nNeo4j driver connection closed.")


if __name__ == "__main__":
    main()
