#!/usr/bin/env python3
"""
SineMorph Subgraph Extraction, Freezing & Image Export Pipeline
================================================================
Delimits a representative sample of 50 subgraphs from SineMorph, freezes the sample
into version-controlled JSON data, renders high-resolution diagram images (PNG, SVG, DOT),
and generates a ready-to-use annotation sheet and interactive HTML review gallery.

Subgraph specification (per Z. Zabokrtsky):
  - 50 seed word nodes (stratified or uniform random)
  - All ancestors transitively (via derived_from and compound_of)
  - 1 or 2 descendants (if any)
  - All morpheme nodes connected to the resulting word node set
  - Cranberry morpheme connections and affix metadata

Usage:
  # Run pipeline in auto mode (tries Neo4j, falls back to local TSVs):
  python neo4j/subgraph_evaluation/export_sample_subgraphs.py

  # Run strictly against local pipeline TSVs:
  python neo4j/subgraph_evaluation/export_sample_subgraphs.py --mode local

  # Run against live Neo4j database:
  python neo4j/subgraph_evaluation/export_sample_subgraphs.py --mode neo4j --uri neo4j+s://... --user neo4j --password ...

  # Specify custom sample size or custom seed words:
  python neo4j/subgraph_evaluation/export_sample_subgraphs.py --sample-size 50 --seed 42 --stratified
  python neo4j/subgraph_evaluation/export_sample_subgraphs.py --words 人性化 碎玻璃 宝贝儿 俱乐部 针线活
"""

import os
import sys
import re
import json
import random
import argparse
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Tuple, Set, Optional
from collections import defaultdict

# Matplotlib configuration for headless rendering and Chinese typography
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

# Global Chinese font configuration
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun', 'Noto Sans CJK SC', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False

# Attempt to load .env from neo4j/ or repo root
try:
    from dotenv import load_dotenv
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    NEO4J_DIR = os.path.dirname(CURRENT_DIR) if os.path.basename(CURRENT_DIR) == "subgraph_evaluation" else CURRENT_DIR
    REPO_ROOT = os.path.dirname(NEO4J_DIR) if os.path.basename(CURRENT_DIR) == "subgraph_evaluation" else os.path.dirname(CURRENT_DIR)
    for env_path in [os.path.join(CURRENT_DIR, ".env"), os.path.join(NEO4J_DIR, ".env"), os.path.join(REPO_ROOT, ".env")]:
        if os.path.exists(env_path):
            load_dotenv(env_path)
            break
except ImportError:
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    NEO4J_DIR = os.path.dirname(CURRENT_DIR) if os.path.basename(CURRENT_DIR) == "subgraph_evaluation" else CURRENT_DIR
    REPO_ROOT = os.path.dirname(NEO4J_DIR) if os.path.basename(CURRENT_DIR) == "subgraph_evaluation" else os.path.dirname(CURRENT_DIR)

# Linguistic Affix inventories (centralized in affix_config, configurable via .env)
try:
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES
except ImportError:
    _cur = os.path.dirname(os.path.abspath(__file__))
    _neo_dir = os.path.dirname(_cur) if os.path.basename(_cur) == "subgraph_evaluation" else _cur
    if _neo_dir not in sys.path:
        sys.path.insert(0, _neo_dir)
    from affix_config import PREFIXES, INFIXES, DERIVATIONAL_SUFFIXES, GRAMMATICAL_SUFFIXES, ALL_SUFFIXES


# ============================================================================
# Data Models
# ============================================================================

@dataclass
class NodeData:
    id: str
    node_type: str  # 'word' or 'morpheme'
    label_text: str  # headword or morph
    pinyin: str = ""
    pos: Optional[str] = None
    freq_ppm: Optional[float] = None
    is_seed: bool = False
    role: str = "word"  # 'seed', 'ancestor', 'descendant', 'morpheme'
    is_ambiguous: bool = False
    is_bound: bool = False
    char_length: int = 1
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EdgeData:
    source_id: str
    target_id: str
    rel_type: str  # 'derived_from', 'compound_of', 'contains_morph', 'combines_into'
    label: str = ""
    affix: Optional[str] = None
    morpheme_type: Optional[str] = None
    branching: Optional[str] = None
    rule_reason: Optional[str] = None
    position: Optional[int] = None
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SubgraphData:
    sample_id: int
    seed_headword: str
    seed_word_id: str
    category: str
    nodes: Dict[str, NodeData] = field(default_factory=dict)
    edges: List[EdgeData] = field(default_factory=list)
    summary: str = ""


# ============================================================================
# Morpheme Extraction Helpers
# ============================================================================

def classify_morpheme_positions(headword: str) -> List[str]:
    """Classifies each character position into root, prefix, suffix, infix.
    
    Special restrictions for '不':
    - '不' is only an infix within 3-character words (in 4+ char words it is a root).
    - In 3-character words, if '不' is followed by '是' (.不是), it is a root, not an infix.
    """
    L = len(headword)
    if L <= 1:
        return ["root"] * L

    types = ["root"] * L
    # Prefix forward
    for i in range(L - 1):
        if headword[i] in PREFIXES:
            types[i] = "prefix"
        else:
            break

    # Suffix backward (index 0 is never suffix)
    for i in range(L - 1, 0, -1):
        if headword[i] in ALL_SUFFIXES and types[i] != "prefix":
            types[i] = "suffix"
        else:
            break

    # Infix strictly inside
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


# ============================================================================
# Graph Extractor (Local Mode)
# ============================================================================

class LocalGraphExtractor:
    """Builds subgraphs directly from the local SineMorph pipeline TSV files."""

    def __init__(self, repo_root: str):
        self.repo_root = repo_root
        self.words_tsv = os.path.join(repo_root, "sinemorph-0.6.tsv")
        self.deriv_tsv = os.path.join(repo_root, "neo4j", "output", "word_base_derivations.tsv")
        self.cran_tsv = os.path.join(repo_root, "neo4j", "output", "cranberry_pairs.tsv")

        print("Loading local datasets...")
        self.load_data()

    def load_data(self):
        # 1. Load words
        self.word_info = {}
        if os.path.exists(self.words_tsv):
            import pandas as pd
            df_words = pd.read_csv(self.words_tsv, sep="\t")
            for _, r in df_words.iterrows():
                hw = str(r["headword"])
                self.word_info[hw] = {
                    "pinyin": str(r.get("pronunc", "")),
                    "freq_ppm": float(r.get("freq_ppm", 0.0)) if pd.notna(r.get("freq_ppm")) else 0.0,
                    "main_pos": str(r.get("main_pos", "")),
                    "pos_distrib": str(r.get("pos_distrib", ""))
                }
            print(f"  Loaded {len(self.word_info):,} words from {os.path.basename(self.words_tsv)}")
        else:
            print(f"  Warning: {self.words_tsv} not found!")

        # 2. Load derivations and compounds
        self.parents = defaultdict(list)   # compound -> list of (base, edge_dict)
        self.children = defaultdict(list)  # base -> list of (compound, edge_dict)
        self.deriv_edges_by_pair = {}

        if os.path.exists(self.deriv_tsv):
            import pandas as pd
            df_deriv = pd.read_csv(self.deriv_tsv, sep="\t")
            for _, r in df_deriv.iterrows():
                c_hw = str(r["compound_headword"])
                b_hw = str(r["base_headword"])
                edge_dict = {
                    "compound_headword": c_hw,
                    "base_headword": b_hw,
                    "relationship": str(r["relationship"]),
                    "attached_morpheme": str(r.get("attached_morpheme", "")),
                    "morpheme_type": str(r.get("morpheme_type", "")),
                    "branching": str(r.get("branching", "")),
                    "rule_reason": str(r.get("rule_reason", "")),
                    "target_word_id": str(r.get("target_base_word_id", ""))
                }
                self.parents[c_hw].append(edge_dict)
                self.children[b_hw].append(edge_dict)
                self.deriv_edges_by_pair[(c_hw, b_hw)] = edge_dict
            print(f"  Loaded {len(df_deriv):,} derivation/compound edges from {os.path.basename(self.deriv_tsv)}")

        # 3. Load cranberry pairs
        self.cranberry_words = {}
        if os.path.exists(self.cran_tsv):
            import pandas as pd
            df_cran = pd.read_csv(self.cran_tsv, sep="\t")
            for _, r in df_cran.iterrows():
                cw = str(r["word_simp"])
                self.cranberry_words[cw] = {
                    "pinyin": str(r.get("word_pinyin", "")),
                    "char1": str(r.get("char1_simp", "")),
                    "char2": str(r.get("char2_simp", "")),
                    "pinyin1": str(r.get("pinyin1", "")),
                    "pinyin2": str(r.get("pinyin2", ""))
                }
            print(f"  Loaded {len(self.cranberry_words):,} cranberry morphemes from {os.path.basename(self.cran_tsv)}")

    def sample_seed_words(self, sample_size: int = 50, seed: int = 42, stratified: bool = True) -> List[Tuple[str, str]]:
        """
        Samples seed words. If stratified, picks a balanced distribution across:
          - Suffix / Prefix derivations (e.g. -化, -性, -者, -儿)
          - Left & Right branching compounds
          - Chained words (has both ancestors and descendants)
          - Cranberry / Monomorphemic words
          - High-frequency root words
        """
        random.seed(seed)
        seeds_with_category: List[Tuple[str, str]] = []

        if not stratified:
            all_words = list(self.word_info.keys())
            chosen = random.sample(all_words, min(sample_size, len(all_words)))
            return [(w, "uniform_random") for w in chosen]

        # 1. Chained words (both parent and child)
        chained = [w for w in self.parents if w in self.children and len(w) >= 2]
        random.shuffle(chained)
        n_chained = min(8, len(chained))
        for w in chained[:n_chained]:
            seeds_with_category.append((w, "multi_hop_chain"))

        # 2. Derivations (suffix / prefix)
        deriv_words = [
            e["compound_headword"] for p_list in self.parents.values() for e in p_list
            if e["relationship"] == "derived_from" and e["compound_headword"] not in [s[0] for s in seeds_with_category]
        ]
        random.shuffle(deriv_words)
        n_deriv = min(18, len(deriv_words))
        for w in deriv_words[:n_deriv]:
            seeds_with_category.append((w, "affix_derivation"))

        # 3. Compounds (compound_of)
        compound_words = [
            e["compound_headword"] for p_list in self.parents.values() for e in p_list
            if e["relationship"] == "compound_of" and e["compound_headword"] not in [s[0] for s in seeds_with_category]
        ]
        random.shuffle(compound_words)
        n_comp = min(16, len(compound_words))
        for w in compound_words[:n_comp]:
            seeds_with_category.append((w, "root_compound"))

        # 4. Cranberry words
        cran_list = [w for w in self.cranberry_words if w in self.word_info and w not in [s[0] for s in seeds_with_category]]
        random.shuffle(cran_list)
        n_cran = min(5, len(cran_list))
        for w in cran_list[:n_cran]:
            seeds_with_category.append((w, "cranberry_monomorphemic"))

        # 5. Root base words (having descendants, but 0 parents)
        root_bases = [
            w for w in self.children if w not in self.parents and w not in [s[0] for s in seeds_with_category]
        ]
        random.shuffle(root_bases)
        n_root = min(3, len(root_bases))
        for w in root_bases[:n_root]:
            seeds_with_category.append((w, "root_base_with_descendants"))

        # Fill any remaining quota
        remaining = sample_size - len(seeds_with_category)
        if remaining > 0:
            leftovers = [w for w in self.word_info if w not in [s[0] for s in seeds_with_category]]
            random.shuffle(leftovers)
            for w in leftovers[:remaining]:
                seeds_with_category.append((w, "additional_sample"))

        return seeds_with_category[:sample_size]

    def extract_subgraph(self, sample_id: int, seed_word: str, category: str) -> SubgraphData:
        """Extracts the exact subgraph for a seed word following Zdenek's specifications."""
        nodes: Dict[str, NodeData] = {}
        edges: List[EdgeData] = []

        # 1. Collect Ancestors transitively
        ancestors: Set[str] = set()
        stack = [seed_word]
        while stack:
            curr = stack.pop()
            for edge_info in self.parents.get(curr, []):
                p = edge_info["base_headword"]
                if p not in ancestors and p != seed_word:
                    ancestors.add(p)
                    stack.append(p)

        # 2. Collect 1 or 2 Descendants (if any)
        descendants: List[str] = []
        for edge_info in self.children.get(seed_word, []):
            c = edge_info["compound_headword"]
            if c not in ancestors and c != seed_word:
                descendants.append(c)
                if len(descendants) >= 2:
                    break

        all_word_texts = {seed_word} | ancestors | set(descendants)

        # 3. Create Word Nodes
        for hw in all_word_texts:
            info = self.word_info.get(hw, {})
            is_seed = (hw == seed_word)
            role = "seed" if is_seed else ("ancestor" if hw in ancestors else "descendant")
            node_id = f"word_{hw}"
            nodes[node_id] = NodeData(
                id=node_id,
                node_type="word",
                label_text=hw,
                pinyin=info.get("pinyin", ""),
                pos=info.get("main_pos", ""),
                freq_ppm=info.get("freq_ppm", 0.0),
                is_seed=is_seed,
                role=role,
                is_ambiguous=False,
                extra={"pos_distrib": info.get("pos_distrib", "")}
            )

        # 4. Create Word-to-Word Edges (within all_word_texts)
        for w1 in all_word_texts:
            for edge_info in self.parents.get(w1, []):
                w2 = edge_info["base_headword"]
                if w2 in all_word_texts:
                    rel = edge_info["relationship"]
                    lbl = f"{rel}\n({edge_info['attached_morpheme']}, {edge_info['morpheme_type']})"
                    edges.append(EdgeData(
                        source_id=f"word_{w1}",
                        target_id=f"word_{w2}",
                        rel_type=rel,
                        label=lbl,
                        affix=edge_info.get("attached_morpheme"),
                        morpheme_type=edge_info.get("morpheme_type"),
                        branching=edge_info.get("branching"),
                        rule_reason=edge_info.get("rule_reason")
                    ))

        # 5. Extract Morphemes connected to each Word
        for hw in all_word_texts:
            word_node_id = f"word_{hw}"
            # Check if word is cranberry
            if hw in self.cranberry_words:
                cran_info = self.cranberry_words[hw]
                cran_morph_id = f"morph_{hw}"
                if cran_morph_id not in nodes:
                    nodes[cran_morph_id] = NodeData(
                        id=cran_morph_id,
                        node_type="morpheme",
                        label_text=hw,
                        pinyin=cran_info.get("pinyin", ""),
                        role="morpheme",
                        is_bound=True,
                        char_length=len(hw)
                    )
                edges.append(EdgeData(
                    source_id=word_node_id,
                    target_id=cran_morph_id,
                    rel_type="contains_morph",
                    label="pos:0 [root]",
                    position=0,
                    morpheme_type="root"
                ))
                # Add constituent single-character morphemes and combines_into edges
                c1, c2 = cran_info.get("char1", ""), cran_info.get("char2", "")
                p1, p2 = cran_info.get("pinyin1", ""), cran_info.get("pinyin2", "")
                if c1:
                    m1_id = f"morph_{c1}"
                    if m1_id not in nodes:
                        nodes[m1_id] = NodeData(id=m1_id, node_type="morpheme", label_text=c1, pinyin=p1, role="morpheme", is_bound=True, char_length=1)
                    else:
                        nodes[m1_id].is_bound = True
                    edges.append(EdgeData(source_id=m1_id, target_id=cran_morph_id, rel_type="combines_into", label="combines_into (pos 0)"))
                if c2:
                    m2_id = f"morph_{c2}"
                    if m2_id not in nodes:
                        nodes[m2_id] = NodeData(id=m2_id, node_type="morpheme", label_text=c2, pinyin=p2, role="morpheme", is_bound=True, char_length=1)
                    else:
                        nodes[m2_id].is_bound = True
                    edges.append(EdgeData(source_id=m2_id, target_id=cran_morph_id, rel_type="combines_into", label="combines_into (pos 1)"))
            else:
                pos_types = classify_morpheme_positions(hw)
                pinyin_str = self.word_info.get(hw, {}).get("pinyin", "")
                pinyin_sylls = pinyin_str.split() if pinyin_str else []

                for idx, char in enumerate(hw):
                    morph_id = f"morph_{char}"
                    morph_pinyin = pinyin_sylls[idx] if idx < len(pinyin_sylls) else ""
                    m_type = pos_types[idx]

                    if morph_id not in nodes:
                        nodes[morph_id] = NodeData(
                            id=morph_id,
                            node_type="morpheme",
                            label_text=char,
                            pinyin=morph_pinyin,
                            role="morpheme",
                            char_length=1
                        )

                    edges.append(EdgeData(
                        source_id=word_node_id,
                        target_id=morph_id,
                        rel_type="contains_morph",
                        label=f"pos:{idx} [{m_type}]",
                        position=idx,
                        morpheme_type=m_type
                    ))

        # Build natural summary
        deriv_summary = [f"{e.source_id.replace('word_','')} -> {e.target_id.replace('word_','')} ({e.rel_type})" for e in edges if e.rel_type in ("derived_from", "compound_of")]
        summary = f"Seed: {seed_word} | Ancestors: {len(ancestors)} | Descendants: {len(descendants)} | Derivations/Compounds: {len(deriv_summary)}"

        return SubgraphData(
            sample_id=sample_id,
            seed_headword=seed_word,
            seed_word_id=f"word_{seed_word}",
            category=category,
            nodes=nodes,
            edges=edges,
            summary=summary
        )


# ============================================================================
# Graph Extractor (Neo4j Live Mode)
# ============================================================================

class Neo4jGraphExtractor:
    """Extracts subgraphs directly from a live Neo4j instance via Cypher."""

    def __init__(self, uri: str, user: str, password: str, database: str = "neo4j"):
        try:
            from neo4j import GraphDatabase
            self.driver = GraphDatabase.driver(uri, auth=(user, password))
            self.driver.verify_connectivity()
            self.database = database
            print(f"Connected to Neo4j successfully at {uri}")
        except Exception as e:
            raise ConnectionError(f"Failed to connect to Neo4j at {uri}: {e}")

    def close(self):
        if hasattr(self, "driver"):
            self.driver.close()

    def sample_seed_words(self, sample_size: int = 50, seed: int = 42) -> List[Tuple[str, str]]:
        query = f"""
        MATCH (w:word)
        WHERE NOT w.is_ambiguous = true AND size(w.headword) >= 2
        WITH w, rand({seed}) AS r
        ORDER BY r
        LIMIT {sample_size}
        RETURN w.headword AS headword
        """
        with self.driver.session(database=self.database) as session:
            result = session.run(query)
            return [(record["headword"], "neo4j_random") for record in result]

    def extract_subgraph(self, sample_id: int, seed_word: str, category: str) -> SubgraphData:
        cypher = """
        MATCH (seed:word {headword: $seed_word})
        WHERE NOT seed.is_ambiguous = true

        // 1. Transitive Ancestors
        OPTIONAL MATCH p_anc = (seed)-[:derived_from|compound_of*0..4]->(anc:word)
        WITH seed, collect(DISTINCT anc) AS ancestors

        // 2. Descendants (1 or 2 hops)
        OPTIONAL MATCH p_desc = (desc:word)-[:derived_from|compound_of*1..2]->(seed)
        WITH seed, ancestors, collect(DISTINCT desc)[..2] AS descendants

        // Combined Word Set
        WITH [seed] + ancestors + descendants AS word_nodes, seed
        UNWIND word_nodes AS w
        WITH collect(DISTINCT w) AS words, seed

        // Word-to-Word Relationships
        UNWIND words AS w1
        OPTIONAL MATCH (w1)-[r:derived_from|compound_of]->(w2:word)
        WHERE w2 IN words
        WITH words, seed, collect(DISTINCT {
            source: w1.headword,
            target: w2.headword,
            type: type(r),
            props: properties(r)
        }) AS word_edges

        // Morphemes attached to words
        UNWIND words AS w
        OPTIONAL MATCH (w)-[r:contains_morph]->(m:morpheme)
        WITH words, seed, word_edges,
             collect(DISTINCT {
                 word: w.headword,
                 morph_id: m.morpheme_id,
                 morph: m.morph,
                 pinyin: m.pinyin,
                 is_bound: m.is_bound,
                 char_length: m.char_length,
                 props: properties(r)
             }) AS morph_records

        RETURN seed, words, word_edges, morph_records
        """
        with self.driver.session(database=self.database) as session:
            record = session.run(cypher, seed_word=seed_word).single()
            if not record or not record["seed"]:
                # Seed not found in live DB
                return SubgraphData(sample_id=sample_id, seed_headword=seed_word, seed_word_id=f"word_{seed_word}", category=category)

            nodes: Dict[str, NodeData] = {}
            edges: List[EdgeData] = []

            # Populate words
            for w in record["words"]:
                hw = w["headword"]
                is_seed = (hw == seed_word)
                node_id = f"word_{hw}"
                nodes[node_id] = NodeData(
                    id=node_id,
                    node_type="word",
                    label_text=hw,
                    pinyin=w.get("pinyin", ""),
                    pos=w.get("main_pos", ""),
                    freq_ppm=w.get("freq_ppm", 0.0),
                    is_seed=is_seed,
                    role="seed" if is_seed else "word"
                )

            # Word edges
            for we in record["word_edges"]:
                if we.get("source") and we.get("target"):
                    s_id = f"word_{we['source']}"
                    t_id = f"word_{we['target']}"
                    edges.append(EdgeData(
                        source_id=s_id,
                        target_id=t_id,
                        rel_type=we["type"],
                        label=f"{we['type']}\n({we['props'].get('attached_morpheme', '')})",
                        extra=we["props"]
                    ))

            # Morphemes and morph edges
            for mr in record["morph_records"]:
                if mr.get("morph"):
                    m_id = f"morph_{mr['morph']}"
                    if m_id not in nodes:
                        nodes[m_id] = NodeData(
                            id=m_id,
                            node_type="morpheme",
                            label_text=mr["morph"],
                            pinyin=mr.get("pinyin", ""),
                            is_bound=bool(mr.get("is_bound", False)),
                            char_length=mr.get("char_length", len(mr["morph"])),
                            role="morpheme"
                        )
                    edges.append(EdgeData(
                        source_id=f"word_{mr['word']}",
                        target_id=m_id,
                        rel_type="contains_morph",
                        label=f"pos:{mr['props'].get('position', 0)} [{mr['props'].get('morpheme_type', 'root')}]",
                        position=mr['props'].get('position'),
                        morpheme_type=mr['props'].get('morpheme_type')
                    ))

            return SubgraphData(
                sample_id=sample_id,
                seed_headword=seed_word,
                seed_word_id=f"word_{seed_word}",
                category=category,
                nodes=nodes,
                edges=edges,
                summary=f"Extracted from Neo4j: {len(nodes)} nodes, {len(edges)} edges"
            )


# ============================================================================
# Visual Diagram Renderer (Matplotlib High-Res PNG / SVG)
# ============================================================================

class SubgraphRenderer:
    """Renders clean, publication-ready diagrams of morphological subgraphs."""

    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        self.img_dir = os.path.join(output_dir, "images")
        self.dot_dir = os.path.join(output_dir, "dot")
        os.makedirs(self.img_dir, exist_ok=True)
        os.makedirs(self.dot_dir, exist_ok=True)

    def compute_layout(self, sub: SubgraphData) -> Dict[str, Tuple[float, float]]:
        """
        Computes clean (x, y) coordinates:
          - Ancestor words placed at top tier
          - Seed word placed in center tier
          - Descendant words placed at bottom tier
          - Morpheme nodes neatly placed to the right of their words
        """
        positions: Dict[str, Tuple[float, float]] = {}

        # Categorize word nodes
        seed_nodes = [n for n in sub.nodes.values() if n.is_seed]
        ancestor_nodes = [n for n in sub.nodes.values() if n.node_type == "word" and n.role == "ancestor"]
        descendant_nodes = [n for n in sub.nodes.values() if n.node_type == "word" and n.role == "descendant"]
        other_words = [n for n in sub.nodes.values() if n.node_type == "word" and not n.is_seed and n.role not in ("ancestor", "descendant")]

        # Determine y-levels for word tiers
        # Base words on top (y=4), Seed in middle (y=2.5), Descendants below (y=1)
        y_ancestor = 4.0
        y_seed = 2.5
        y_descendant = 1.0

        # Position words on x-axis
        def place_row(nodes_list, y_val, x_center=2.0, x_span=3.0):
            if not nodes_list:
                return
            n = len(nodes_list)
            if n == 1:
                positions[nodes_list[0].id] = (x_center, y_val)
            else:
                spacing = x_span / max(1, n - 1)
                start_x = x_center - (x_span / 2.0)
                for i, node in enumerate(nodes_list):
                    positions[node.id] = (start_x + i * spacing, y_val)

        place_row(ancestor_nodes + other_words, y_ancestor, x_center=2.5, x_span=3.5)
        place_row(seed_nodes, y_seed, x_center=2.5, x_span=1.0)
        place_row(descendant_nodes, y_descendant, x_center=2.5, x_span=3.0)

        # Position morphemes
        # Map word_id -> list of attached morpheme nodes
        word_to_morphs = defaultdict(list)
        for e in sub.edges:
            if e.rel_type == "contains_morph":
                if e.target_id in sub.nodes:
                    word_to_morphs[e.source_id].append(sub.nodes[e.target_id])

        # Deduplicate and place morphemes to the right column
        morph_placed: Set[str] = set()
        m_x_base = 5.5

        for word_id, m_list in word_to_morphs.items():
            if word_id in positions:
                w_x, w_y = positions[word_id]
                for idx, m_node in enumerate(m_list):
                    if m_node.id not in morph_placed:
                        # Stagger slightly based on position
                        pos_offset = (idx - (len(m_list) - 1) / 2.0) * 0.7
                        positions[m_node.id] = (m_x_base + (idx % 2) * 1.5, w_y + pos_offset)
                        morph_placed.add(m_node.id)

        # Catch any unplaced morphemes
        y_cursor = 4.0
        for n_id, n_data in sub.nodes.items():
            if n_id not in positions:
                positions[n_id] = (m_x_base, y_cursor)
                y_cursor -= 0.8

        return positions

    def render_subgraph(self, sub: SubgraphData, save_png: bool = True, save_svg: bool = True) -> Dict[str, str]:
        """Renders the subgraph to PNG, SVG, and DOT formats."""
        positions = self.compute_layout(sub)

        # Calculate bounding box
        xs = [pos[0] for pos in positions.values()] or [2.0]
        ys = [pos[1] for pos in positions.values()] or [2.5]
        min_x, max_x = min(xs) - 1.2, max(xs) + 1.8
        min_y, max_y = min(ys) - 1.0, max(ys) + 1.2
        fig_w = max(9.0, (max_x - min_x) * 1.3)
        fig_h = max(6.5, (max_y - min_y) * 1.3)

        fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=180)
        ax.set_facecolor("#FAFAFC")
        fig.patch.set_facecolor("#FFFFFF")

        # 1. Draw Edges
        for e in sub.edges:
            if e.source_id not in positions or e.target_id not in positions:
                continue
            x1, y1 = positions[e.source_id]
            x2, y2 = positions[e.target_id]

            if e.rel_type == "derived_from":
                color = "#1565C0"  # Deep Blue
                ls = "-"
                lw = 2.0
                arrowstyle = "-|>"
                mut = 16
            elif e.rel_type == "compound_of":
                color = "#00796B"  # Teal
                ls = "-"
                lw = 2.0
                arrowstyle = "-|>"
                mut = 16
            elif e.rel_type == "contains_morph":
                color = "#78909C"  # Blue Grey
                ls = "--"
                lw = 1.2
                arrowstyle = "-|>"
                mut = 12
            else:
                color = "#6A1B9A"  # Purple
                ls = ":"
                lw = 1.5
                arrowstyle = "-|>"
                mut = 14

            # Draw curved or straight arrow
            rad = 0.08 if abs(y1 - y2) > 0.1 else 0.0
            ax.annotate(
                "",
                xy=(x2, y2),
                xytext=(x1, y1),
                arrowprops=dict(
                    arrowstyle=arrowstyle,
                    color=color,
                    lw=lw,
                    linestyle=ls,
                    mutation_scale=mut,
                    shrinkA=22,
                    shrinkB=22,
                    connectionstyle=f"arc3,rad={rad}"
                )
            )

            # Edge text label
            if e.label:
                mid_x = (x1 + x2) / 2.0 + (0.1 if rad != 0 else 0)
                mid_y = (y1 + y2) / 2.0 + (0.1 if rad != 0 else 0)
                ax.text(
                    mid_x, mid_y, e.label,
                    fontsize=8, color=color, fontweight="semibold",
                    ha="center", va="center",
                    bbox=dict(boxstyle="round,pad=0.2", facecolor="#FFFFFF", edgecolor=color, alpha=0.9, lw=0.8)
                )

        # 2. Draw Nodes
        for n_id, n in sub.nodes.items():
            if n_id not in positions:
                continue
            x, y = positions[n_id]

            if n.is_seed:
                # Seed word: Warm golden amber with bold border
                bg_color = "#FFF8E1"
                border_color = "#F57F17"
                w, h = 1.8, 0.95
                title_badge = "[SEED WORD] "
                title_color = "#B71C1C"
                lw = 2.2
            elif n.role == "ancestor":
                # Ancestor base word: Soft Blue
                bg_color = "#E1F5FE"
                border_color = "#0288D1"
                w, h = 1.6, 0.85
                title_badge = "[BASE] "
                title_color = "#01579B"
                lw = 1.6
            elif n.role == "descendant":
                # Descendant word: Soft Purple
                bg_color = "#F3E5F5"
                border_color = "#7B1FA2"
                w, h = 1.6, 0.85
                title_badge = "[DESC] "
                title_color = "#4A148C"
                lw = 1.6
            elif n.char_length > 1:
                # Multi-character bound morpheme (连绵词): Emerald
                bg_color = "#E8F5E9"
                border_color = "#2E7D32"
                w, h = 1.5, 0.75
                title_badge = "[BOUND] "
                title_color = "#1B5E20"
                lw = 1.8
            else:
                # Standard Morpheme: Mint green rounded pill
                bg_color = "#F1F8E9"
                border_color = "#558B2F"
                w, h = 1.3, 0.7
                title_badge = ""
                title_color = "#33691E"
                lw = 1.3

            rect = patches.FancyBboxPatch(
                (x - w / 2, y - h / 2), w, h,
                boxstyle="round,pad=0.08,rounding_size=0.15",
                facecolor=bg_color, edgecolor=border_color, linewidth=lw, zorder=3
            )
            ax.add_patch(rect)

            # Node Labels
            main_text = f"{title_badge}{n.label_text}"
            ax.text(
                x, y + 0.14, main_text,
                ha="center", va="center", fontsize=11, fontweight="bold",
                color=title_color, zorder=4
            )

            # Secondary text
            sub_parts = []
            if n.pinyin:
                sub_parts.append(n.pinyin)
            if n.pos:
                sub_parts.append(n.pos)
            if n.freq_ppm is not None and n.freq_ppm > 0:
                sub_parts.append(f"{n.freq_ppm:.1f} ppm")

            sub_text = " | ".join(sub_parts)
            if sub_text:
                ax.text(
                    x, y - 0.16, sub_text,
                    ha="center", va="center", fontsize=8, color="#424242", zorder=4
                )

        # Title and Header
        title_text = f"Sample #{sub.sample_id:02d}: {sub.seed_headword}  [{sub.category}]"
        ax.set_title(title_text, fontsize=14, fontweight="bold", pad=16, color="#212121")

        # Legend at bottom
        legend_elements = [
            patches.Patch(facecolor="#FFF8E1", edgecolor="#F57F17", label="Seed Word"),
            patches.Patch(facecolor="#E1F5FE", edgecolor="#0288D1", label="Base Word (Ancestor)"),
            patches.Patch(facecolor="#F3E5F5", edgecolor="#7B1FA2", label="Derived Word (Descendant)"),
            patches.Patch(facecolor="#F1F8E9", edgecolor="#558B2F", label="Morpheme Node"),
            matplotlib.lines.Line2D([0], [0], color="#1565C0", lw=2, label="[:derived_from]"),
            matplotlib.lines.Line2D([0], [0], color="#00796B", lw=2, label="[:compound_of]"),
            matplotlib.lines.Line2D([0], [0], color="#78909C", lw=1.2, ls="--", label="[:contains_morph]")
        ]
        ax.legend(
            handles=legend_elements, loc="lower center", bbox_to_anchor=(0.5, -0.08),
            ncol=4, frameon=True, fontsize=8, facecolor="#FFFFFF", edgecolor="#E0E0E0"
        )

        ax.set_xlim(min_x, max_x)
        ax.set_ylim(min_y - 0.4, max_y)
        ax.axis("off")

        safe_seed = re.sub(r'[^\w\-_]', '_', sub.seed_headword)
        base_name = f"sample_{sub.sample_id:02d}_{safe_seed}"
        out_paths = {}

        if save_png:
            png_path = os.path.join(self.img_dir, f"{base_name}.png")
            fig.savefig(png_path, bbox_inches="tight", facecolor=fig.get_facecolor(), dpi=180)
            out_paths["png"] = png_path

        if save_svg:
            svg_path = os.path.join(self.img_dir, f"{base_name}.svg")
            fig.savefig(svg_path, bbox_inches="tight", facecolor=fig.get_facecolor())
            out_paths["svg"] = svg_path

        plt.close(fig)

        # Also generate Graphviz .dot file for native Graphviz users
        dot_path = os.path.join(self.dot_dir, f"{base_name}.dot")
        self.export_dot(sub, dot_path)
        out_paths["dot"] = dot_path

        return out_paths

    def export_dot(self, sub: SubgraphData, filepath: str):
        """Exports subgraph in Graphviz DOT format with Chinese typography."""
        lines = [
            "digraph SineMorphSubgraph {",
            "    rankdir=BT;",
            '    node [fontname="Microsoft YaHei, SimSun", shape=box, style="rounded,filled", fontsize=10];',
            '    edge [fontname="Microsoft YaHei, SimSun", fontsize=8];',
            ""
        ]

        for n_id, n in sub.nodes.items():
            fill = "#FFF8E1" if n.is_seed else ("#E1F5FE" if n.role == "ancestor" else ("#F3E5F5" if n.role == "descendant" else "#F1F8E9"))
            color = "#F57F17" if n.is_seed else ("#0288D1" if n.role == "ancestor" else ("#7B1FA2" if n.role == "descendant" else "#558B2F"))
            label = f"{n.label_text}\\n{n.pinyin} {n.pos or ''}".strip()
            lines.append(f'    "{n.id}" [label="{label}", fillcolor="{fill}", color="{color}", penwidth=1.5];')

        lines.append("")
        for e in sub.edges:
            e_color = "#1565C0" if e.rel_type == "derived_from" else ("#00796B" if e.rel_type == "compound_of" else "#78909C")
            style = "dashed" if e.rel_type == "contains_morph" else "solid"
            lbl = e.label.replace("\n", " ")
            lines.append(f'    "{e.source_id}" -> "{e.target_id}" [label="{lbl}", color="{e_color}", style="{style}"];')

        lines.append("}")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))


# ============================================================================
# Interactive HTML Gallery & Annotation Form Generator
# ============================================================================

def generate_interactive_html(subgraphs: List[SubgraphData], output_dir: str):
    """Generates a standalone, beautiful HTML review gallery with built-in annotation tools."""
    html_path = os.path.join(output_dir, "index.html")

    samples_json = []
    for s in subgraphs:
        safe_seed = re.sub(r'[^\w\-_]', '_', s.seed_headword)
        img_name = f"sample_{s.sample_id:02d}_{safe_seed}.svg"
        samples_json.append({
            "sample_id": s.sample_id,
            "seed": s.seed_headword,
            "category": s.category,
            "num_nodes": len(s.nodes),
            "num_edges": len(s.edges),
            "summary": s.summary,
            "image": f"images/{img_name}",
            "png_image": f"images/sample_{s.sample_id:02d}_{safe_seed}.png"
        })

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>SineMorph 0.6 - Quality Evaluation & Subgraph Gallery</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+SC:wght@400;500;700&display=swap" rel="stylesheet">
    <style>
        :root {{
            --primary: #1565c0;
            --primary-light: #e3f2fd;
            --success: #2e7d32;
            --warning: #f57f17;
            --danger: #c62828;
            --bg: #f8fafc;
            --card-bg: #ffffff;
            --border: #e2e8f0;
            --text-main: #0f172a;
            --text-muted: #64748b;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: 'Inter', 'Noto Sans SC', sans-serif;
            background-color: var(--bg);
            color: var(--text-main);
            padding: 24px;
            line-height: 1.5;
        }}
        .header {{
            background: linear-gradient(135deg, #1e3a8a, #0284c7);
            color: white;
            padding: 28px 32px;
            border-radius: 14px;
            margin-bottom: 24px;
            box-shadow: 0 10px 25px -5px rgba(2, 132, 199, 0.2);
        }}
        .header h1 {{ font-size: 26px; font-weight: 700; margin-bottom: 8px; }}
        .header p {{ color: #e0f2fe; font-size: 14px; max-width: 800px; }}
        .stats-bar {{
            display: flex; gap: 16px; margin-top: 20px; flex-wrap: wrap;
        }}
        .stat-badge {{
            background: rgba(255, 255, 255, 0.15);
            backdrop-filter: blur(8px);
            padding: 6px 14px; border-radius: 20px;
            font-size: 13px; font-weight: 500;
        }}
        .toolbar {{
            display: flex; gap: 12px; margin-bottom: 20px; align-items: center; flex-wrap: wrap;
            background: var(--card-bg); padding: 14px 18px; border-radius: 10px; border: 1px solid var(--border);
        }}
        .search-box {{
            flex: 1; min-width: 200px; padding: 8px 14px; border: 1px solid var(--border);
            border-radius: 8px; font-size: 14px; outline: none;
        }}
        .filter-select {{
            padding: 8px 12px; border: 1px solid var(--border); border-radius: 8px; font-size: 14px; background: white;
        }}
        .btn {{
            padding: 8px 16px; border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer;
            border: none; transition: all 0.2s;
        }}
        .btn-primary {{ background: var(--primary); color: white; }}
        .btn-primary:hover {{ background: #0d47a1; }}
        .btn-export {{ background: var(--success); color: white; }}
        .btn-export:hover {{ background: #1b5e20; }}

        .grid {{
            display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 20px;
        }}
        .card {{
            background: var(--card-bg); border: 1px solid var(--border); border-radius: 12px;
            overflow: hidden; transition: transform 0.2s, box-shadow 0.2s; display: flex; flex-direction: column;
        }}
        .card:hover {{
            transform: translateY(-3px);
            box-shadow: 0 12px 20px -8px rgba(0, 0, 0, 0.1);
        }}
        .card-header {{
            padding: 14px 18px; border-bottom: 1px solid var(--border);
            display: flex; justify-content: space-between; align-items: center;
        }}
        .card-title {{ font-size: 17px; font-weight: 700; color: #1e293b; }}
        .card-badge {{
            font-size: 11px; font-weight: 600; text-transform: uppercase;
            padding: 3px 8px; border-radius: 6px; background: var(--primary-light); color: var(--primary);
        }}
        .card-img-container {{
            background: #ffffff; padding: 12px; text-align: center; border-bottom: 1px solid var(--border);
            cursor: pointer;
        }}
        .card-img {{
            max-width: 100%; height: 210px; object-fit: contain;
        }}
        .card-body {{ padding: 14px 18px; font-size: 13px; flex: 1; }}
        .card-summary {{ color: var(--text-muted); margin-bottom: 12px; }}
        
        .annotation-area {{
            background: #f8fafc; padding: 10px; border-radius: 8px; border: 1px solid var(--border);
        }}
        .annotation-area select, .annotation-area input {{
            width: 100%; padding: 6px 10px; margin-top: 6px; font-size: 12px;
            border: 1px solid var(--border); border-radius: 6px;
        }}

        /* Modal */
        .modal {{
            display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(15, 23, 42, 0.7); backdrop-filter: blur(4px); z-index: 1000;
            justify-content: center; align-items: center; padding: 24px;
        }}
        .modal-content {{
            background: white; border-radius: 14px; max-width: 1100px; width: 100%; max-height: 90vh;
            display: flex; flex-direction: column; overflow: hidden; box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.25);
        }}
        .modal-header {{
            padding: 16px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between;
            align-items: center; font-weight: 700; font-size: 18px;
        }}
        .modal-body {{
            padding: 20px; overflow-y: auto; text-align: center; background: #fafafa;
        }}
        .modal-body img {{
            max-width: 100%; height: auto; border-radius: 8px;
        }}
        .close-btn {{ font-size: 24px; cursor: pointer; color: var(--text-muted); }}
    </style>
</head>
<body>
    <div class="header">
        <h1>SineMorph 0.6 - Quality Evaluation Sample Gallery</h1>
        <p>A frozen, representative sample of 50 subgraphs delimited for morphological quality annotation. Inspect word derivations, cranberry compounding, and morpheme attachments.</p>
        <div class="stats-bar">
            <span class="stat-badge">Sample Size: {len(subgraphs)} Subgraphs</span>
            <span class="stat-badge">Coverage: Suffix Derivations, Compounds, Cranberry, Multi-Hop</span>
            <span class="stat-badge">Status: Frozen for Annotation</span>
        </div>
    </div>

    <div class="toolbar">
        <input type="text" id="searchInput" class="search-box" placeholder="Search headword or pinyin...">
        <select id="categoryFilter" class="filter-select">
            <option value="ALL">All Categories</option>
            <option value="affix_derivation">Affix Derivations (-化, -性, -儿, etc.)</option>
            <option value="root_compound">Root Compounds</option>
            <option value="multi_hop_chain">Multi-Hop Chains</option>
            <option value="cranberry_monomorphemic">Cranberry Morphemes</option>
            <option value="root_base_with_descendants">Base Words</option>
        </select>
        <button class="btn btn-export" onclick="exportAnnotationsTSV()">Download Annotations (TSV)</button>
        <button class="btn btn-primary" onclick="window.print()">Print Report / PDF</button>
    </div>

    <div class="grid" id="sampleGrid"></div>

    <!-- Modal for full size inspection -->
    <div class="modal" id="imageModal" onclick="closeModal(event)">
        <div class="modal-content" onclick="event.stopPropagation()">
            <div class="modal-header">
                <span id="modalTitle">Sample Inspection</span>
                <span class="close-btn" onclick="closeModal()">&times;</span>
            </div>
            <div class="modal-body">
                <img id="modalImg" src="" alt="Sample Subgraph">
            </div>
        </div>
    </div>

    <script>
        const samples = {json.dumps(samples_json, ensure_ascii=False)};
        const annotations = {{}};

        function renderCards() {{
            const grid = document.getElementById('sampleGrid');
            const search = document.getElementById('searchInput').value.toLowerCase();
            const category = document.getElementById('categoryFilter').value;

            grid.innerHTML = '';
            samples.forEach(s => {{
                if (search && !s.seed.toLowerCase().includes(search) && !s.summary.toLowerCase().includes(search)) return;
                if (category !== 'ALL' && s.category !== category) return;

                const card = document.createElement('div');
                card.className = 'card';
                card.innerHTML = `
                    <div class="card-header">
                        <span class="card-title">#${{s.sample_id.toString().padStart(2, '0')}} ${{s.seed}}</span>
                        <span class="card-badge">${{s.category.replace(/_/g, ' ')}}</span>
                    </div>
                    <div class="card-img-container" onclick="openModal('${{s.image}}', '#${{s.sample_id}} ${{s.seed}}')">
                        <img src="${{s.image}}" alt="${{s.seed}}" class="card-img" onerror="this.src='${{s.png_image}}'">
                    </div>
                    <div class="card-body">
                        <div class="card-summary">${{s.summary}}</div>
                        <div class="annotation-area">
                            <label style="font-weight:600; font-size:12px;">Annotate Quality:</label>
                            <select onchange="updateAnnotation(${{s.sample_id}}, 'status', this.value)">
                                <option value="">Select Judgment...</option>
                                <option value="CORRECT">✅ Fully Correct</option>
                                <option value="INCORRECT">❌ Problematic Spot</option>
                                <option value="PARTIAL">⚠️ Partially Correct</option>
                            </select>
                            <input type="text" placeholder="Error type (e.g. wrong base, affix error, false compound)"
                                   onchange="updateAnnotation(${{s.sample_id}}, 'notes', this.value)">
                        </div>
                    </div>
                `;
                grid.appendChild(card);
            }});
        }}

        function updateAnnotation(id, key, val) {{
            if (!annotations[id]) annotations[id] = {{ status: '', notes: '' }};
            annotations[id][key] = val;
        }}

        function exportAnnotationsTSV() {{
            let tsv = "sample_id\\tseed_word\\tcategory\\tjudgment\\terror_notes\\n";
            samples.forEach(s => {{
                const a = annotations[s.sample_id] || {{ status: 'UNANNOTATED', notes: '' }};
                tsv += `${{s.sample_id}}\\t${{s.seed}}\\t${{s.category}}\\t${{a.status || 'UNANNOTATED'}}\\t${{a.notes || ''}}\\n`;
            }});
            const blob = new Blob([tsv], {{ type: 'text/tab-separated-values' }});
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = "sinemorph_0.6_evaluation_annotated.tsv";
            a.click();
        }}

        function openModal(imgSrc, title) {{
            document.getElementById('modalImg').src = imgSrc;
            document.getElementById('modalTitle').textContent = title;
            document.getElementById('imageModal').style.display = 'flex';
        }}
        function closeModal() {{
            document.getElementById('imageModal').style.display = 'none';
        }}

        document.getElementById('searchInput').addEventListener('input', renderCards);
        document.getElementById('categoryFilter').addEventListener('change', renderCards);
        renderCards();
    </script>
</body>
</html>
"""
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"  Generated interactive review gallery: {html_path}")


# ============================================================================
# Annotation Sheet Generator (TSV & CSV)
# ============================================================================

def generate_annotation_sheets(subgraphs: List[SubgraphData], output_dir: str):
    """Generates TSV and CSV spreadsheets ready for annotators to fill in."""
    tsv_path = os.path.join(output_dir, "annotation_sheet.tsv")
    csv_path = os.path.join(output_dir, "annotation_sheet.csv")

    headers = [
        "sample_id",
        "seed_word",
        "category",
        "num_words",
        "num_derivations",
        "num_morphemes",
        "subgraph_summary",
        "image_file",
        # Annotation columns to be filled by human evaluators:
        "is_correct (Yes/No/Partial)",
        "error_category (wrong_base/wrong_affix/false_compound/cranberry_error/segmentation/other)",
        "problematic_nodes_or_edges",
        "annotator_notes"
    ]

    rows = []
    for s in subgraphs:
        safe_seed = re.sub(r'[^\w\-_]', '_', s.seed_headword)
        img_file = f"images/sample_{s.sample_id:02d}_{safe_seed}.png"
        num_deriv = len([e for e in s.edges if e.rel_type in ("derived_from", "compound_of")])
        num_words = len([n for n in s.nodes.values() if n.node_type == "word"])
        num_morph = len([n for n in s.nodes.values() if n.node_type == "morpheme"])

        rows.append([
            str(s.sample_id),
            s.seed_headword,
            s.category,
            str(num_words),
            str(num_deriv),
            str(num_morph),
            s.summary,
            img_file,
            "",  # is_correct
            "",  # error_category
            "",  # problematic_nodes_or_edges
            ""   # annotator_notes
        ])

    # Write TSV
    with open(tsv_path, "w", encoding="utf-8") as f:
        f.write("\t".join(headers) + "\n")
        for r in rows:
            f.write("\t".join(r) + "\n")

    # Write CSV
    import csv
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)

    print(f"  Generated annotation TSV: {tsv_path}")
    print(f"  Generated annotation CSV: {csv_path}")


# ============================================================================
# Main CLI Pipeline
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Extract, freeze, and export representative subgraphs from SineMorph for quality annotation."
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "local", "neo4j"],
        default="auto",
        help="Data extraction mode: 'auto' (tries Neo4j, falls back to local), 'local', or 'neo4j' (default: auto)"
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=50,
        help="Number of subgraphs to sample (default: 50)"
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducible sampling (default: 42)"
    )
    parser.add_argument(
        "--stratified",
        action="store_true",
        default=True,
        help="Use stratified sampling across derivation types, compounds, and cranberry words (default: True)"
    )
    parser.add_argument(
        "--words",
        nargs="+",
        help="List of specific headwords to evaluate instead of sampling"
    )
    parser.add_argument(
        "--output-dir",
        default=os.path.join(CURRENT_DIR, "samples"),
        help="Output directory for frozen JSON, images, and sheets"
    )
    parser.add_argument(
        "--skip-images",
        action="store_true",
        help="Skip image rendering (only produce JSON data and annotation sheets)"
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
        help="Neo4j database name"
    )

    args = parser.parse_args()
    os.makedirs(args.output_dir, exist_ok=True)

    print("==================================================================")
    print("  SineMorph Subgraph Quality Evaluation & Image Export Pipeline  ")
    print("==================================================================")

    # 1. Initialize Extractor
    extractor = None
    if args.mode in ("auto", "neo4j"):
        try:
            print(f"Attempting Neo4j connection ({args.uri})...")
            extractor = Neo4jGraphExtractor(args.uri, args.user, args.password, args.database)
        except Exception as e:
            if args.mode == "neo4j":
                print(f"Error: Neo4j connection failed in strict 'neo4j' mode: {e}")
                sys.exit(1)
            print(f"Notice: Neo4j connection unavailable ({e}). Falling back to local pipeline TSV mode.")
            extractor = LocalGraphExtractor(REPO_ROOT)
    else:
        extractor = LocalGraphExtractor(REPO_ROOT)

    # 2. Select Seed Words
    if args.words:
        seed_list = [(w, "custom_specified") for w in args.words]
    else:
        seed_list = extractor.sample_seed_words(
            sample_size=args.sample_size,
            seed=args.seed,
            stratified=args.stratified if hasattr(extractor, "sample_seed_words") else False
        )

    print(f"\nExtracting {len(seed_list)} subgraphs...")
    subgraphs: List[SubgraphData] = []
    for idx, (headword, category) in enumerate(seed_list, start=1):
        sub = extractor.extract_subgraph(sample_id=idx, seed_word=headword, category=category)
        subgraphs.append(sub)

    # 3. Freeze Dataset to JSON
    json_path = os.path.join(args.output_dir, f"evaluation_sample_{len(subgraphs)}.json")
    frozen_payload = {
        "metadata": {
            "dataset": "SineMorph 0.6",
            "sample_size": len(subgraphs),
            "random_seed": args.seed,
            "mode": args.mode,
            "criteria": "50 word seeds, transitive ancestors, 1-2 descendants, connected morphemes"
        },
        "samples": [
            {
                "sample_id": s.sample_id,
                "seed_headword": s.seed_headword,
                "seed_word_id": s.seed_word_id,
                "category": s.category,
                "summary": s.summary,
                "nodes": {k: asdict(v) for k, v in s.nodes.items()},
                "edges": [asdict(e) for e in s.edges]
            }
            for s in subgraphs
        ]
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(frozen_payload, f, ensure_ascii=False, indent=2)
    print(f"\n[1/4] Frozen sample dataset saved to: {json_path}")

    # 4. Generate Images (PNG, SVG, DOT)
    if not args.skip_images:
        print(f"\n[2/4] Rendering high-resolution diagram images (PNG, SVG, DOT)...")
        renderer = SubgraphRenderer(args.output_dir)
        for i, sub in enumerate(subgraphs, start=1):
            paths = renderer.render_subgraph(sub, save_png=True, save_svg=True)
            if i % 10 == 0 or i == len(subgraphs):
                print(f"  Rendered {i}/{len(subgraphs)} subgraphs...")
    else:
        print("\n[2/4] Skipping image rendering (--skip-images flag active).")

    # 5. Generate Annotation Spreadsheets
    print(f"\n[3/4] Generating annotation sheets (TSV, CSV)...")
    generate_annotation_sheets(subgraphs, args.output_dir)

    # 6. Generate Interactive HTML Gallery
    print(f"\n[4/4] Generating interactive review gallery (HTML)...")
    generate_interactive_html(subgraphs, args.output_dir)

    print("\n==================================================================")
    print("  Pipeline Completed Successfully!")
    print(f"  Output directory: {args.output_dir}")
    print(f"  - Frozen Data:    evaluation_sample_{len(subgraphs)}.json")
    print(f"  - Diagrams:       images/ (*.png, *.svg)")
    print(f"  - Graphviz DOT:   dot/ (*.dot)")
    print(f"  - Sheets:         annotation_sheet.tsv / .csv")
    print(f"  - Review Gallery: index.html")
    print("==================================================================")


if __name__ == "__main__":
    main()
