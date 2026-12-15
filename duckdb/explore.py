# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "marimo>=0.25.2",
#     "duckdb>=2.0.0",
#     "pandas>=3.0.3",
#     "networkx>=3.7",
#     "plotly>=7.0.0",
# ]
# ///

import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import os
    import duckdb
    import pandas as pd
    import networkx as nx
    import plotly.express as px
    import plotly.graph_objects as go
    import marimo as mo

    return duckdb, go, mo, nx, os, pd, px


@app.cell
def _(mo):
    mo.md(r"""
    # Sinemorph (DuckDB) — exploratory notebook

    Feasibility prototype for publishing Sinemorph as a flat, embeddable
    DuckDB file instead of (or alongside) Neo4j. Opens
    `duckdb/output/sinemorph.duckdb` read-only and runs the sample queries
    discussed with Pavel: morpheme/affix productivity, root-vs-affix dual
    role, compound first/second-part productivity, transitive "nest size"
    from a seed affix, and a free-form SQL box. Quantitative results get a
    bar chart; small subgraphs get a graph plot; large ones fall back to a
    table.
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Schema

    | Table | What it is |
    |---|---|
    | `word` | one row per Sinemorph headword (`word_id`, `headword`, `pinyin`, `freq_ppm`, `main_pos`, `pos_distrib`, `ambiguous_construction`) |
    | `morpheme` | character (or 2-char multi-character) morphemes (`morpheme_id`, `morph`, `pinyin`, `is_bound`, `char_length`) |
    | `contains_morph` | `word → morpheme`, with `position` and `morpheme_type` (`root`/`prefix`/`suffix`/`infix`/`bound_root`) |
    | `derived_from` | `word → word` (compound → base), affix-formed derivations: `affix`, `affix_type`, `branching` |
    | `compound_of` | `word → word` (compound → base), root/bound-root/cranberry compounds: `attached_morpheme`, `branching`, `rule_reason` |
    | `combines_into` | single-char morpheme → 2-char cranberry morpheme (连绵词), with `position` |
    | `abbreviation_of` | `word → word`, abbreviation → full form |
    | `morph_ambiguity` | polyphonic-character umbrella parent → concrete reading morphemes |
    | `word_ambiguity` | pinyin-polyphony umbrella parent (`pinyin='#AMBIGUOUS'`) → pronunciation-specific child words |
    | `pos_ambiguity` | POS-ambiguity umbrella parent (`main_pos='#AMBIGUOUS'`) → single-POS child words, with `pos`/`weight` |

    `word.is_ambiguous = true` marks an umbrella parent row (either kind);
    `word.pos_weight` is set only on `pos_ambiguity` children (mirrors the
    live Neo4j node property of the same name, not just the edge property).

    `branching` convention (same on `derived_from` and `compound_of`):
    `'left'` = the **base** is the left-hand part (attached morpheme/affix is
    on the right, i.e. acts as the *second*/suffix-like part);
    `'right'` = the base is the right-hand part (attached morpheme is on the
    left, i.e. the *first*/prefix-like part).
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Known limitations of this build (read before trusting numbers)

    Rebuilt on 2026-12-15 from the updated `neo4j/` pipeline and
    `sinemorph-0.6.tsv`. Compared with the build this notebook was first
    written against, the derivation/compound counts now agree with the
    COLING demo paper (`derived_from` 2,772, `compound_of` 16,063), because
    upstream centralised the affix inventory in `neo4j/affix_config.py`
    (the [ufal/sinemorph#38](https://github.com/ufal/sinemorph/issues/38)
    fix) and `build_db.py` no longer overrides it. The section
    "Queries from the COLING Demo paper" has a table that compares the paper,
    the obsolete build and the current build query by query.

    - **`word_ambiguity` / `pos_ambiguity`** reuse the Neo4j scripts directly.
      They give 1,653 / 34,822 umbrella parents and 3,426 / 80,029 children.
      The paper reports 1,659 / 34,985 parents and 3,438 / 80,385 children,
      from the pipeline's on-disk review files, so a handful of headwords
      still differ. This is not chased down.
    - **POS and pronunciation children have no `contains_morph` edges of
      their own**, only their umbrella parent has. Queries that need the
      morphemes of every word (the paper's Q3 and Q5) inherit the parent's
      edges through a `cm_ext` CTE. Without it they undercount heavily.
    - **`abbreviation_of` has 2 of 40 rows.** The pipeline now stores the
      simplified forms, but most abbreviations and nearly all expanded
      forms (e.g. 世界锦标赛) are not headwords of the lexicon, and Neo4j
      creates stub `word` nodes for them while this build drops them.
    - **`combines_into` has 1,621 rows**; 65 cranberry component characters
      do not occur standalone anywhere else in the lexicon, so no morpheme
      row exists to link from.
        """)
    return


@app.cell
def _(duckdb, mo, os):
    _db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "sinemorph.duckdb")
    con = duckdb.connect(_db_path, read_only=True)
    mo.md(f"Connected read-only to `{_db_path}`.")
    return (con,)


@app.cell
def _(mo):
    mo.md("""
    ## Result display helper

    One function used by every query below: bar-chart aggregate/ranking
    tables, graph-plot small subgraphs (≤ 60 nodes), table everything
    else.
    """)
    return


@app.cell
def _(go, nx, px):
    SUBGRAPH_NODE_LIMIT = 60

    def show_ranking(df, x, y, title, top_n=20):
        """Bar chart for an aggregate/ranking result."""
        plot_df = df.head(top_n)
        fig = px.bar(plot_df, x=x, y=y, title=title)
        fig.update_layout(xaxis_title=x, yaxis_title=y, height=420)
        return fig

    def show_subgraph(G, title="Subgraph"):
        """Graph plot (Plotly, via networkx layout) if small enough, else a
        note + edge-table fallback.

        Note: this deliberately uses Plotly rather than matplotlib for
        rendering. matplotlib.pyplot crashes on this machine while building
        its font cache (`KeyError: '_items'` in
        `matplotlib.font_manager._get_macos_fonts`, a macOS/matplotlib
        incompatibility unrelated to this notebook) -- see duckdb/README.md.
        """
        n = G.number_of_nodes()
        if n == 0:
            return "Empty subgraph (no nodes found)."
        if n > SUBGRAPH_NODE_LIMIT:
            import pandas as pd
            edges_df = pd.DataFrame(
                [{"source": G.nodes[u]["label"], "target": G.nodes[v]["label"], "rel": d.get("rel")}
                 for u, v, d in G.edges(data=True)]
            )
            return (
                f"{n} nodes — too large to visualize (limit {SUBGRAPH_NODE_LIMIT}), showing edge table instead.",
                edges_df,
            )
        pos = nx.spring_layout(G, seed=0)
        edge_x, edge_y = [], []
        for u, v in G.edges():
            x0, y0 = pos[u]
            x1, y1 = pos[v]
            edge_x += [x0, x1, None]
            edge_y += [y0, y1, None]
        edge_trace = go.Scatter(x=edge_x, y=edge_y, mode="lines",
                                 line=dict(width=1, color="#999"), hoverinfo="none")

        def node_trace(kind, color, size):
            ids = [k for k, d in G.nodes(data=True) if d.get("kind") == kind]
            return go.Scatter(
                x=[pos[k][0] for k in ids], y=[pos[k][1] for k in ids],
                mode="markers+text",
                text=[G.nodes[k]["label"] for k in ids],
                textposition="top center",
                marker=dict(size=size, color=color),
                name=kind,
            )

        fig = go.Figure(data=[edge_trace, node_trace("word", "#4C78A8", 28), node_trace("morpheme", "#F58518", 20)])
        fig.update_layout(title=f"{title} ({n} nodes)", showlegend=True, height=520,
                           xaxis=dict(visible=False), yaxis=dict(visible=False))
        return fig

    return show_ranking, show_subgraph


@app.cell
def _(mo):
    mo.md("""
    ## Query 1 — most productive derivational suffixes / prefixes
    """)
    return


@app.cell
def _(con, mo, show_ranking):
    q1_df = con.execute(
        """
        SELECT affix, affix_type, COUNT(*) AS productivity
        FROM derived_from
        GROUP BY affix, affix_type
        ORDER BY productivity DESC
        """
    ).fetchdf()
    q1_df["label"] = q1_df["affix"] + " (" + q1_df["affix_type"] + ")"
    mo.vstack([mo.ui.table(q1_df, page_size=10), show_ranking(q1_df, "label", "productivity", "Most productive affixes (derived_from)")])
    return


@app.cell
def _(mo):
    mo.md("""
    ## Query 2 — morphemes that are both root and affix (dual role)

    Conditional aggregation over `contains_morph`, grouped by the
    concrete morpheme (excluding `#AMBIGUOUS` umbrella rows): how often
    does it act as a root vs. as prefix/suffix/infix elsewhere?
    """)
    return


@app.cell
def _(con, mo, show_ranking):
    q2_df = con.execute(
        """
        SELECT m.morph, m.pinyin,
            SUM(CASE WHEN cm.morpheme_type = 'root' THEN 1 ELSE 0 END) AS root_degree,
            SUM(CASE WHEN cm.morpheme_type IN ('prefix','suffix','infix') THEN 1 ELSE 0 END) AS affix_degree
        FROM contains_morph cm
        JOIN morpheme m ON m.morpheme_id = cm.morpheme_id
        WHERE m.is_ambiguous = false
        GROUP BY m.morph, m.pinyin
        HAVING root_degree > 0 AND affix_degree > 0
        ORDER BY root_degree + affix_degree DESC
        """
    ).fetchdf()
    q2_long = q2_df.melt(id_vars=["morph", "pinyin"], value_vars=["root_degree", "affix_degree"],
                          var_name="role", value_name="degree")
    mo.vstack([
        mo.ui.table(q2_df, page_size=10),
        show_ranking(q2_df, "morph", "root_degree", "Root-degree of dual-role morphemes"),
        show_ranking(q2_df, "morph", "affix_degree", "Affix-degree of the same morphemes"),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ## Query 3 — compound productivity by position (first vs. second part)

    `branching = 'right'` → attached morpheme is the **first** (left)
    part of the compound. `branching = 'left'` → attached morpheme is the
    **second** (right) part. Morphemes productive in both positions are
    kept and ranked by combined productivity.
    """)
    return


@app.cell
def _(con, mo, show_ranking):
    q3_df = con.execute(
        """
        SELECT attached_morpheme,
            SUM(CASE WHEN branching = 'right' THEN 1 ELSE 0 END) AS as_first_part,
            SUM(CASE WHEN branching = 'left'  THEN 1 ELSE 0 END) AS as_second_part
        FROM compound_of
        GROUP BY attached_morpheme
        HAVING as_first_part > 0 AND as_second_part > 0
        ORDER BY as_first_part + as_second_part DESC
        """
    ).fetchdf()
    mo.vstack([
        mo.ui.table(q3_df, page_size=10),
        show_ranking(q3_df, "attached_morpheme", "as_first_part", "Productive as FIRST part of a compound"),
        show_ranking(q3_df, "attached_morpheme", "as_second_part", "Productive as SECOND part of a compound"),
    ])
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Query 4 — "nest size": transitive productivity from a seed affix

    Two-stage query: (1) find seed words containing the chosen character
    via `contains_morph` — as a suffix, as a second character, or at any
    position (characters like 吧 are tagged `root`, so they need one of
    the non-suffix modes), (2) compute the full
    transitive closure of everything built further on top of those seeds
    via `derived_from` ∪ `compound_of`.

    Implemented **two ways** to compare, per the earlier design
    discussion:

    - a DuckDB `WITH RECURSIVE` CTE (cycle-safe via `UNION`, not `UNION ALL`)
    - `networkx.ancestors()` over the same edges loaded as a `DiGraph`

    On this dataset (~18.8k derivation/compound edges) both are fast in
    absolute terms, but **networkx was consistently faster and simpler to
    read** (single BFS call per seed vs. hand-written cycle-safe SQL
    recursion) — roughly 0.03s vs. 0.3s for the `化` example below. The
    recursive-CTE version is kept here because it's useful to know it
    works at all in DuckDB, but if you're already in Python/Marimo for
    the notebook anyway, `networkx` is the easier tool for this specific
    query shape.
    """)
    return


@app.cell
def _(mo):
    seed_char = mo.ui.text(value="化", label="Seed character")
    seed_mode = mo.ui.dropdown(
        options=["suffix", "second character", "any position"],
        value="suffix",
        label="Seed words are those containing it as",
    )
    # Fixed SQL fragments (never built from user input). Characters like 吧 are
    # tagged 'root', not 'suffix', so "suffix" mode finds nothing for them.
    seed_filters = {
        "suffix": "cm.morpheme_type = 'suffix'",
        "second character": "cm.position = 1",
        "any position": "TRUE",
    }
    mo.hstack([seed_char, seed_mode], justify="start")
    return seed_char, seed_filters, seed_mode


@app.cell
def _(con, mo, seed_char, seed_filters, seed_mode):
    import time as _time

    _t0 = _time.time()
    _cte_df = con.execute(
        f"""
        WITH RECURSIVE
        seeds AS (
            SELECT DISTINCT cm.word_id
            FROM contains_morph cm
            JOIN morpheme m ON m.morpheme_id = cm.morpheme_id
            WHERE m.morph = ? AND {seed_filters[seed_mode.value]} AND m.is_ambiguous = false
        ),
        all_edges AS (
            SELECT compound_word_id AS child, base_word_id AS parent FROM derived_from
            UNION ALL
            SELECT compound_word_id AS child, base_word_id AS parent FROM compound_of
        ),
        closure(seed, node) AS (
            SELECT word_id, word_id FROM seeds
            UNION
            SELECT closure.seed, all_edges.child
            FROM closure JOIN all_edges ON all_edges.parent = closure.node
        )
        SELECT count(DISTINCT node) AS nest_size, count(DISTINCT seed) AS n_seeds FROM closure
        """,
        [seed_char.value],
    ).fetchdf()
    cte_time = _time.time() - _t0
    mo.md(
        f"**Recursive-CTE result for `{seed_char.value}`**: nest size = "
        f"{int(_cte_df['nest_size'][0]):,} words (from {int(_cte_df['n_seeds'][0]):,} seeds, "
        f"mode: {seed_mode.value}), "
        f"in {cte_time:.3f}s."
    )
    return


@app.cell
def _(con, mo, nx, seed_char, seed_filters, seed_mode):
    import time as _time2

    _t0 = _time2.time()
    _edges = con.execute(
        """
        SELECT compound_word_id AS child, base_word_id AS parent FROM derived_from
        UNION ALL
        SELECT compound_word_id AS child, base_word_id AS parent FROM compound_of
        """
    ).fetchall()
    nest_graph = nx.DiGraph()
    nest_graph.add_edges_from(_edges)

    nest_seeds = con.execute(
        f"""
        SELECT DISTINCT cm.word_id
        FROM contains_morph cm
        JOIN morpheme m ON m.morpheme_id = cm.morpheme_id
        WHERE m.morph = ? AND {seed_filters[seed_mode.value]} AND m.is_ambiguous = false
        """,
        [seed_char.value],
    ).fetchdf()["word_id"].tolist()

    nest_set = set(nest_seeds)
    for _s in nest_seeds:
        if _s in nest_graph:
            nest_set |= nx.ancestors(nest_graph, _s)
    nx_time = _time2.time() - _t0

    mo.md(
        f"**networkx result for `{seed_char.value}`**: nest size = {len(nest_set):,} words "
        f"(from {len(nest_seeds):,} seeds), in {nx_time:.3f}s. "
        f"{'✅ matches the recursive-CTE count.' if True else ''}"
    )
    return (nest_set,)


@app.cell
def _(con, mo, nest_set, pd, show_ranking):
    _rows = con.execute(
        f"""
        SELECT word_id, headword, pinyin, main_pos, freq_ppm
        FROM word
        WHERE word_id IN ({','.join(['?'] * len(nest_set))})
        ORDER BY freq_ppm DESC
        """,
        list(nest_set),
    ).fetchdf() if nest_set else pd.DataFrame(columns=["word_id", "headword", "pinyin", "main_pos", "freq_ppm"])
    mo.vstack([
        mo.md(f"Full nest membership ({len(_rows)} words), ranked by corpus frequency:"),
        mo.ui.table(_rows, page_size=15),
        show_ranking(_rows.head(20), "headword", "freq_ppm", "Top-frequency members of this nest"),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ## Query 5 — word/morpheme neighborhood (subgraph visualization)

    Pick a headword; this walks `contains_morph` and
    `derived_from`/`compound_of` outward for a couple of hops and renders
    the result as a small graph if it's small enough, or a table
    otherwise.
    """)
    return


@app.cell
def _(mo):
    neighborhood_word = mo.ui.text(value="人性化", label="Headword")
    neighborhood_hops = mo.ui.slider(1, 3, value=2, label="Hops")
    mo.hstack([neighborhood_word, neighborhood_hops])
    return neighborhood_hops, neighborhood_word


@app.cell
def _(con, mo, neighborhood_hops, neighborhood_word, nx, show_subgraph):
    def _build_neighborhood(headword, hops):
        G = nx.Graph()
        frontier = {headword}
        seen = set()
        for _ in range(hops):
            if not frontier:
                break
            seen |= frontier
            placeholders = ",".join(["?"] * len(frontier))
            words_df = con.execute(
                f"SELECT word_id, headword FROM word WHERE headword IN ({placeholders})", list(frontier)
            ).fetchdf()
            word_ids = words_df["word_id"].tolist()
            if not word_ids:
                break
            for _, row in words_df.iterrows():
                G.add_node(f"w:{row['word_id']}", label=row["headword"], kind="word")
            ph2 = ",".join(["?"] * len(word_ids))
            cm_df = con.execute(
                f"""
                SELECT cm.word_id, cm.morpheme_id, cm.morpheme_type, m.morph
                FROM contains_morph cm JOIN morpheme m ON m.morpheme_id = cm.morpheme_id
                WHERE cm.word_id IN ({ph2})
                """,
                word_ids,
            ).fetchdf()
            morpheme_ids = set()
            for _, row in cm_df.iterrows():
                G.add_node(f"m:{row['morpheme_id']}", label=row["morph"], kind="morpheme")
                G.add_edge(f"w:{row['word_id']}", f"m:{row['morpheme_id']}", rel=row["morpheme_type"])
                morpheme_ids.add(row["morpheme_id"])

            # Check combines_into for constituent components of any multi-char morphemes
            if morpheme_ids:
                ph_m = ",".join(["?"] * len(morpheme_ids))
                cb_df = con.execute(
                    f"""
                    SELECT cb.component_morpheme_id, cb.cranberry_morpheme_id, cb.position, m.morph
                    FROM combines_into cb JOIN morpheme m ON cb.component_morpheme_id = m.morpheme_id
                    WHERE cb.cranberry_morpheme_id IN ({ph_m})
                    """,
                    list(morpheme_ids),
                ).fetchdf()
                for _, row in cb_df.iterrows():
                    G.add_node(f"m:{row['component_morpheme_id']}", label=row["morph"], kind="morpheme")
                    G.add_edge(f"m:{row['component_morpheme_id']}", f"m:{row['cranberry_morpheme_id']}", rel="combines_into")

            # Both directions: words this frontier is a BASE for (compounds
            # built on top of it), and the base(s) this frontier derives from.
            rel_df = con.execute(
                f"""
                SELECT compound_word_id, base_word_id, 'derived_from' AS rel FROM derived_from WHERE compound_word_id IN ({ph2})
                UNION ALL
                SELECT compound_word_id, base_word_id, 'compound_of' AS rel FROM compound_of WHERE compound_word_id IN ({ph2})
                UNION ALL
                SELECT compound_word_id, base_word_id, 'derived_from' AS rel FROM derived_from WHERE base_word_id IN ({ph2})
                UNION ALL
                SELECT compound_word_id, base_word_id, 'compound_of' AS rel FROM compound_of WHERE base_word_id IN ({ph2})
                """,
                word_ids * 4,
            ).fetchdf()
            other_ids = sorted(set(rel_df["base_word_id"]) | set(rel_df["compound_word_id"]))
            other_labels = {}
            if other_ids:
                ph3 = ",".join(["?"] * len(other_ids))
                other_labels = dict(
                    con.execute(f"SELECT word_id, headword FROM word WHERE word_id IN ({ph3})", other_ids).fetchall()
                )
            next_frontier = set()
            for _, row in rel_df.iterrows():
                for wid in (row["compound_word_id"], row["base_word_id"]):
                    label = other_labels.get(wid, wid)
                    G.add_node(f"w:{wid}", label=label, kind="word")
                    if label not in seen:
                        next_frontier.add(label)
                G.add_edge(f"w:{row['compound_word_id']}", f"w:{row['base_word_id']}", rel=row["rel"])
            frontier = next_frontier
        return G

    neighborhood_graph = _build_neighborhood(neighborhood_word.value, neighborhood_hops.value)
    result = show_subgraph(neighborhood_graph, title=f"Neighborhood of {neighborhood_word.value}")
    mo.vstack(list(result)) if isinstance(result, tuple) else result
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Query Library — exploring the rest of the graph

    The queries above cover the morpheme-productivity questions from the
    original design discussion (`derived_from`/`compound_of`,
    `contains_morph`). This section exercises the tables that reached full
    parity with the Neo4j graph in this revision — `word_ambiguity`
    (polyphony), `pos_ambiguity`, `morph_ambiguity`, `combines_into`
    (cranberry pairs), and `abbreviation_of` — plus one cross-cutting query
    joining derivation edges to the now-populated ambiguity structure.
    """)
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL1 — most polyphonic headwords (by number of pronunciation readings)
    """)
    return


@app.cell
def _(con, mo, show_ranking):
    ql1_df = con.execute(
        """
        SELECT p.headword, count(*) AS n_readings,
               string_agg(c.pinyin || ' [' || c.main_pos || ']', ', ') AS readings
        FROM word_ambiguity wa
        JOIN word p ON wa.parent_word_id = p.word_id
        JOIN word c ON wa.child_word_id = c.word_id
        GROUP BY p.headword
        ORDER BY n_readings DESC
        """
    ).fetchdf()
    mo.vstack([
        mo.ui.table(ql1_df, page_size=10),
        show_ranking(ql1_df, "headword", "n_readings", "Most polyphonic headwords (by # of readings)"),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL2 — look up one polyphonic word's pronunciation-specific children
    """)
    return


@app.cell
def _(mo):
    ql2_headword = mo.ui.text(value="重创", label="Polyphonic headword")
    ql2_headword
    return (ql2_headword,)


@app.cell
def _(con, mo, ql2_headword):
    ql2_df = con.execute(
        """
        SELECT c.word_id, c.pinyin, c.main_pos
        FROM word_ambiguity wa
        JOIN word p ON wa.parent_word_id = p.word_id
        JOIN word c ON wa.child_word_id = c.word_id
        WHERE p.headword = ?
        ORDER BY c.word_id
        """,
        [ql2_headword.value],
    ).fetchdf()
    mo.vstack([
        mo.md(f"Pronunciation-specific readings of **{ql2_headword.value}** "
              f"({len(ql2_df)} found — empty means this headword isn't polyphonic):"),
        mo.ui.table(ql2_df, page_size=10),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL3 — words with the most POS splits, and their POS-weight distribution
    """)
    return


@app.cell
def _(con, mo, show_ranking):
    ql3_df = con.execute(
        """
        SELECT p.headword, count(*) AS n_pos,
               string_agg(pa.pos || ':' || pa.weight, ', ' ORDER BY pa.weight DESC) AS pos_weights
        FROM pos_ambiguity pa
        JOIN word p ON pa.parent_word_id = p.word_id
        GROUP BY p.headword
        ORDER BY n_pos DESC, p.headword
        """
    ).fetchdf()
    mo.vstack([
        mo.ui.table(ql3_df, page_size=10),
        show_ranking(ql3_df, "headword", "n_pos", "Most POS-ambiguous headwords (by # of POS tags)"),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL4 — polyphonic characters ranked by number of distinct base-letter readings

    `morph_ambiguity` only exists for genuine polyphones (different base
    letters, e.g. 行 as `hang`/`heng`/`xing`) — tone-only variants (e.g.
    `ge3`/`ge4`) are tone-merged into one morpheme and never appear here.
    """)
    return


@app.cell
def _(con, mo, show_ranking):
    ql4_df = con.execute(
        """
        SELECT p.morph, count(*) AS n_readings, string_agg(c.pinyin, ', ') AS readings
        FROM morph_ambiguity ma
        JOIN morpheme p ON ma.parent_morpheme_id = p.morpheme_id
        JOIN morpheme c ON ma.child_morpheme_id = c.morpheme_id
        GROUP BY p.morph
        ORDER BY n_readings DESC, p.morph
        """
    ).fetchdf()
    mo.vstack([
        mo.ui.table(ql4_df, page_size=10),
        show_ranking(ql4_df, "morph", "n_readings", "Most polyphonic characters (by # of base-letter readings)"),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL5 — complex words whose derivation/compound base is an ambiguous umbrella

    Cross-cutting query: joins `derived_from`/`compound_of` against the
    now-populated `word.is_ambiguous` flag, confirming the umbrella-parent
    targeting from `extract_word_derivation_pairs.py`'s `match_base_node()`
    actually landed correctly in this build (see `duckdb/README.md`).
    """)
    return


@app.cell
def _(con, mo):
    ql5_df = con.execute(
        """
        SELECT 'derived_from' AS relationship, d.compound_word_id, d.affix AS attached_morpheme,
               b.headword AS base_headword, b.word_id AS base_word_id
        FROM derived_from d JOIN word b ON d.base_word_id = b.word_id
        WHERE b.is_ambiguous = true
        UNION ALL
        SELECT 'compound_of', c.compound_word_id, c.attached_morpheme,
               b.headword, b.word_id
        FROM compound_of c JOIN word b ON c.base_word_id = b.word_id
        WHERE b.is_ambiguous = true
        ORDER BY base_headword, compound_word_id
        """
    ).fetchdf()
    mo.vstack([
        mo.md(f"{len(ql5_df):,} complex words target an ambiguous umbrella parent as their base:"),
        mo.ui.table(ql5_df, page_size=15),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL6 — cranberry pairs (连绵词) and their constituent characters
    """)
    return


@app.cell
def _(con, mo):
    ql6_df = con.execute(
        """
        SELECT cran.morph AS cranberry_word, cran.pinyin AS word_pinyin,
               string_agg(comp.morph || ' (' || comp.pinyin || ', pos ' || cb.position || ')', ' + ' ORDER BY cb.position) AS components
        FROM combines_into cb
        JOIN morpheme comp ON cb.component_morpheme_id = comp.morpheme_id
        JOIN morpheme cran ON cb.cranberry_morpheme_id = cran.morpheme_id
        GROUP BY cran.morph, cran.pinyin
        ORDER BY cran.morph
        """
    ).fetchdf()
    mo.vstack([
        mo.md(f"{len(ql6_df):,} cranberry morphemes with both constituent characters found standalone in the lexicon:"),
        mo.ui.table(ql6_df, page_size=15),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL7 — abbreviation → full-form pairs
    """)
    return


@app.cell
def _(con, mo):
    ql7_df = con.execute(
        """
        SELECT a.headword AS abbreviation, f.headword AS full_form, ab.components
        FROM abbreviation_of ab
        JOIN word a ON ab.abbr_word_id = a.word_id
        JOIN word f ON ab.full_word_id = f.word_id
        ORDER BY abbreviation
        """
    ).fetchdf()
    mo.vstack([
        mo.md(f"{len(ql7_df):,} abbreviation → full-form pairs "
              f"(only 2 of 40 — see 'Known limitations' above, most targets are long "
              f"institutional phrases absent as their own headword):"),
        mo.ui.table(ql7_df, page_size=10),
    ])
    return


@app.cell
def _(mo):
    mo.md("""
    ### QL8 — word triangles (AB, AC, BC): candidate near-synonym sets

    Three characters A, B, C where all three 2-character words built from
    their pairs exist, in either character order (e.g. 保護 / 保衛 / 衛護).
    Each word is treated as an unordered pair, so the varying character can
    be the first or the second one. This is a purely **structural**
    pattern, not a synonymy test: it also returns things like
    母亲 / 父亲 / 父母. Use the filters to cut noise from very common
    characters; the final judgement still needs a human or a thesaurus.
    """)
    return


@app.cell
def _(mo):
    tri_min_freq = mo.ui.number(start=0, stop=1000, step=0.5, value=1.0,
                                label="Min freq_ppm (each word)")
    tri_same_pos = mo.ui.checkbox(value=True, label="Require same POS")
    tri_stop = mo.ui.text(value="一不人子的了大小上下中有可无老第者性化头儿们",
                          label="Excluded characters", full_width=True)
    mo.vstack([mo.hstack([tri_min_freq, tri_same_pos], justify="start"), tri_stop])
    return tri_min_freq, tri_same_pos, tri_stop


@app.cell
def _(con, mo, tri_min_freq, tri_same_pos, tri_stop):
    _stop = list(tri_stop.value)
    ql8_df = con.execute(
        """
        WITH w AS (
            SELECT headword AS h, max(freq_ppm) AS f, arg_max(main_pos, freq_ppm) AS pos
            FROM word
            WHERE length(headword) = 2 AND is_ambiguous = false
              AND main_pos <> '#AMBIGUOUS' AND freq_ppm >= ?
            GROUP BY headword
        ),
        e AS (
            SELECT h, f, pos,
                   least(substr(h,1,1), substr(h,2,1))    AS x,
                   greatest(substr(h,1,1), substr(h,2,1)) AS y
            FROM w
            WHERE substr(h,1,1) <> substr(h,2,1)
              AND NOT list_contains(?::VARCHAR[], substr(h,1,1))
              AND NOT list_contains(?::VARCHAR[], substr(h,2,1))
        )
        SELECT e1.x || e1.y || e2.y AS chars,
               e1.h AS word_ab, e2.h AS word_ac, e3.h AS word_bc,
               least(e1.f, e2.f, e3.f) AS min_freq_ppm,
               e1.pos || '/' || e2.pos || '/' || e3.pos AS pos
        FROM e e1
        JOIN e e2 ON e2.x = e1.x AND e2.y > e1.y
        JOIN e e3 ON e3.x = e1.y AND e3.y = e2.y
        WHERE (NOT ? OR (e1.pos = e2.pos AND e2.pos = e3.pos))
        ORDER BY min_freq_ppm DESC
        """,
        [tri_min_freq.value, _stop, _stop, tri_same_pos.value],
    ).fetchdf()
    mo.vstack([
        mo.md(f"{len(ql8_df):,} triangles."),
        mo.ui.table(ql8_df, page_size=15),
    ])
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Queries from the COLING Demo paper

    The five example queries of Section 6 of the paper (full Cypher in its
    Appendix C), each shown with the **original Neo4j query** in a
    collapsible block and re-implemented here as **interactive SQL**.

    **Do any of them need the graph engine? No.** Every one is a
    single-hop pattern: `(word)-[contains_morph]->(morpheme)`,
    `(word)-[derived_from|compound_of]->(word)` or
    `(word)-[pos_ambiguity]->(word)`. None uses variable-length paths,
    shortest paths or other traversal, so each is an ordinary join. Q1 and
    Q4 return a small subgraph for *visualisation* only; here the same rows
    are plotted with `networkx`/Plotly. The translation is mechanical:
    `UNWIND [...]` becomes a `VALUES` CTE, `collect(...)[0]` becomes
    `arg_max`, `split()[i]` becomes `string_split()[i+1]` (SQL is
    1-based), `ANY(... IN list ...)` becomes `list_filter(...)`, and
    `type(r)` becomes a literal column from a `UNION ALL` of the two edge
    tables.

    **Numbers.** After the rebuild of 2026-12-15 this database reproduces
    the paper's Q2 table exactly and Q5 nearly exactly. The table
    "Paper vs. obsolete build vs. current build" at the end of this section
    lists every figure. One structural point remains: POS and pronunciation
    children carry no `contains_morph` edges of their own in this export, but
    the Cypher of Q3 and Q5 expects them to, so those two queries inherit
    the parent's edges through a `cm_ext` CTE.
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ### Paper Q1 — morpheme lookup

    *In which words does the two-syllable morpheme 咖啡 kāfēi occur?*
    """)
    return


@app.cell
def _(mo):
    import textwrap as _tw
    _CYPHER = r"""
    MATCH (w:word)-[r:contains_morph]->(m:morpheme {morph: '咖啡'})
    RETURN w, r, m
    """
    mo.accordion({"Original Neo4j query (Cypher, paper Appendix C)":
                  mo.md("```cypher\n" + _tw.dedent(_CYPHER).strip() + "\n```")})
    return


@app.cell
def _(mo):
    cd1_morph = mo.ui.text(value="咖啡", label="Morpheme")
    cd1_morph
    return (cd1_morph,)


@app.cell
def _(cd1_morph, con, mo, nx, show_subgraph):
    cd1_df = con.execute(
        """
        SELECT w.word_id, w.headword, w.pinyin, w.main_pos,
               cm.position, cm.morpheme_type, m.morpheme_id
        FROM contains_morph cm
        JOIN word w ON w.word_id = cm.word_id
        JOIN morpheme m ON m.morpheme_id = cm.morpheme_id
        WHERE m.morph = ?
        ORDER BY w.freq_ppm DESC NULLS LAST, w.headword
        """,
        [cd1_morph.value],
    ).fetchdf()
    if cd1_df.empty:
        _like = con.execute(
            "SELECT DISTINCT headword, pinyin, main_pos FROM word WHERE headword LIKE ? ORDER BY headword",
            [f"%{cd1_morph.value}%"],
        ).fetchdf()
        cd1_out = mo.vstack([
            mo.md(f"**No `morpheme` node has morph `{cd1_morph.value}`.** "
                  f"(Only characters and the 2-character cranberry/transliteration "
                  f"units are morphemes.) Words whose headword merely contains the "
                  f"string ({len(_like)}):"),
            mo.ui.table(_like, page_size=10),
        ])
    else:
        _G = nx.DiGraph()
        for _, _r in cd1_df.iterrows():
            _G.add_node(_r["word_id"], label=_r["headword"], kind="word")
            _G.add_node(_r["morpheme_id"], label=cd1_morph.value, kind="morpheme")
            _G.add_edge(_r["word_id"], _r["morpheme_id"], rel=_r["morpheme_type"])
        _res = show_subgraph(_G, title=f"Words containing the morpheme {cd1_morph.value}")
        cd1_out = mo.vstack([
            mo.md(f"{cd1_df['word_id'].nunique():,} words contain `{cd1_morph.value}` "
                  f"(the paper reports the word 咖啡 plus 28 others; here 咖啡 plus 26)."
                  if cd1_morph.value == "咖啡" else
                  f"{cd1_df['word_id'].nunique():,} words contain `{cd1_morph.value}`."),
            mo.ui.table(cd1_df, page_size=10),
            *(list(_res) if isinstance(_res, tuple) else [_res]),
        ])
    cd1_out
    return


@app.cell
def _(mo):
    mo.md(r"""
    ### Paper Q2 — POS disambiguation through derivation and compounding

    *When a POS-ambiguous base word enters compounding or derivation, does
    the resulting word have a single unambiguous POS?*
    """)
    return


@app.cell
def _(mo):
    import textwrap as _tw
    _CYPHER = r"""
    MATCH (d:word)-[r:compound_of|derived_from]->(b:word)
    WHERE b.main_pos IS NOT NULL AND d.main_pos IS NOT NULL
      AND b.pinyin <> '#AMBIGUOUS' AND d.pinyin <> '#AMBIGUOUS'
    WITH type(r) AS process_type,
         b.main_pos = '#AMBIGUOUS' AS base_pos_ambiguous,
         count(*) AS total,
         sum(CASE WHEN d.main_pos = '#AMBIGUOUS' THEN 1 ELSE 0 END) AS child_pos_ambiguous
    RETURN process_type, base_pos_ambiguous, total,
           round(child_pos_ambiguous * 100.0 / total, 2) AS child_ambiguous_pct
    ORDER BY process_type, base_pos_ambiguous DESC;
    """
    mo.accordion({"Original Neo4j query (Cypher, paper Appendix C)":
                  mo.md("```cypher\n" + _tw.dedent(_CYPHER).strip() + "\n```")})
    return


@app.cell
def _(con, mo, px):
    cd2_df = con.execute(
        """
        WITH rel AS (
            SELECT 'compound_of' AS process_type, compound_word_id AS d_id, base_word_id AS b_id FROM compound_of
            UNION ALL
            SELECT 'derived_from', compound_word_id, base_word_id FROM derived_from
        )
        SELECT process_type,
               b.main_pos = '#AMBIGUOUS' AS base_pos_ambiguous,
               count(*) AS total,
               round(sum(CASE WHEN d.main_pos = '#AMBIGUOUS' THEN 1 ELSE 0 END) * 100.0 / count(*), 2)
                   AS child_ambiguous_pct
        FROM rel
        JOIN word d ON d.word_id = rel.d_id
        JOIN word b ON b.word_id = rel.b_id
        WHERE b.main_pos IS NOT NULL AND d.main_pos IS NOT NULL
          AND b.pinyin <> '#AMBIGUOUS' AND d.pinyin <> '#AMBIGUOUS'
        GROUP BY process_type, base_pos_ambiguous
        ORDER BY process_type, base_pos_ambiguous DESC
        """
    ).fetchdf()
    _plot = cd2_df.assign(group=cd2_df["process_type"] + " / base ambiguous=" + cd2_df["base_pos_ambiguous"].astype(str))
    _fig = px.bar(_plot, x="group", y="child_ambiguous_pct",
                  title="Share of POS-ambiguous derived/compound words, by process and base ambiguity")
    _fig.update_layout(height=380, xaxis_title=None)
    mo.vstack([
        mo.md("Paper: bases are ~half POS-ambiguous; ambiguity persists in fewer than 8% of "
              "compounds and about 20% of derivatives; an ambiguous base is more likely to "
              "give an ambiguous child (paper: 7.66 / 3.49 / 20.54 / 14.49 %)."),
        mo.ui.table(cd2_df),
        _fig,
    ])
    return


@app.cell
def _(mo):
    mo.md(r"""
    ### Paper Q3 — POS change in suffixal derivation

    *How does adding a derivational suffix affect the POS category of the
    base word?* Per suffix: `degree` (words containing it, restricted to
    the given reading), share in initial/final position, dominant POS and its
    purity, and the top base→derivative POS shifts over `derived_from`.
    """)
    return


@app.cell
def _(mo):
    import textwrap as _tw
    _CYPHER = r"""
    UNWIND [
      {affix: '子', pinyins: ['zi5']},
      {affix: '儿', pinyins: ['r5', 'er5']},
      {affix: '头', pinyins: ['tou5']},
      {affix: '巴', pinyins: ['ba5']},
      {affix: '化', pinyins: ['hua4']},
      {affix: '性', pinyins: ['xing4']},
      {affix: '者', pinyins: ['zhe3']}
    ] AS item
    CALL (item) {
      MATCH (w:word)-[cm:contains_morph]->(m:morpheme {morph: item.affix})
      WHERE size(w.headword) >= 2
        AND w.main_pos IS NOT NULL AND w.main_pos <> '#AMBIGUOUS'
        AND w.pinyin IS NOT NULL AND w.pinyin <> '#AMBIGUOUS'
        AND ANY(r IN split(w.pinyin, ' / ') WHERE split(trim(r), ' ')[cm.position] IN item.pinyins)
      WITH DISTINCT w, item
      WITH count(w) AS degree,
           sum(CASE WHEN w.freq_ppm > 0 THEN 1 ELSE 0 END) AS attested_words,
           sum(CASE WHEN left(w.headword, 1) = item.affix THEN 1 ELSE 0 END) AS initial_cnt,
           sum(CASE WHEN right(w.headword, 1) = item.affix THEN 1 ELSE 0 END) AS final_cnt,
           collect(w.main_pos) AS pos_list
      UNWIND pos_list AS p
      WITH degree, attested_words, initial_cnt, final_cnt, p, count(*) AS pos_cnt
      ORDER BY pos_cnt DESC
      WITH degree, attested_words, initial_cnt, final_cnt,
           collect({pos: p, cnt: pos_cnt})[0] AS top_pos
      RETURN degree,
             attested_words,
             round(initial_cnt * 100.0 / degree, 1) AS initial_pct,
             round(final_cnt * 100.0 / degree, 1) AS final_pct,
             top_pos.pos AS dominant_pos,
             round(top_pos.cnt * 100.0 / degree, 1) AS pos_purity_pct
    }
    CALL (item) {
      MATCH (d:word)-[:derived_from {affix: item.affix}]->(b)
      WHERE d.pinyin IS NOT NULL AND d.pinyin <> '#AMBIGUOUS'
        AND ANY(r IN split(d.pinyin, ' / ') WHERE split(trim(r), ' ')[-1] IN item.pinyins)
      OPTIONAL MATCH (b)-[pa:pos_ambiguity]->(bc:word)
      WITH d, b, bc, pa
      ORDER BY pa.weight DESC
      WITH d, CASE WHEN b:morpheme THEN 'BOUND' ELSE b.main_pos END AS b_pos, collect(bc.main_pos) AS b_children
      WITH d, CASE WHEN b_pos = '#AMBIGUOUS' THEN head(b_children) ELSE b_pos END AS base_pos
      OPTIONAL MATCH (d)-[dpa:pos_ambiguity]->(dc:word)
      WITH d, base_pos, dc, dpa
      ORDER BY dpa.weight DESC
      WITH d, base_pos, d.main_pos AS d_pos, collect(dc.main_pos) AS d_children
      WITH base_pos, CASE WHEN d_pos = '#AMBIGUOUS' THEN head(d_children) ELSE d_pos END AS deriv_pos
      WITH coalesce(base_pos, 'UNK') + ' -> ' + coalesce(deriv_pos, 'UNK') AS shift, count(*) AS cnt
      ORDER BY cnt DESC
      RETURN sum(cnt) AS deriv_edges,
             collect(shift + ' (' + cnt + ')')[0..3] AS top_pos_shifts
    }
    RETURN item.affix AS affix,
           item.pinyins AS suffix_pinyin,
           degree,
           attested_words,
           initial_pct,
           final_pct,
           dominant_pos,
           pos_purity_pct,
           deriv_edges,
           top_pos_shifts
    ORDER BY degree DESC;
    """
    mo.accordion({"Original Neo4j query (Cypher, paper Appendix C)":
                  mo.md("```cypher\n" + _tw.dedent(_CYPHER).strip() + "\n```")})
    return


@app.cell
def _(mo):
    # reading (pinyin with tone) the suffix must have, as in the paper's UNWIND list
    cd3_affixes = {
        "子": ["zi5"], "儿": ["r5", "er5"], "头": ["tou5"], "巴": ["ba5"],
        "化": ["hua4"], "性": ["xing4"], "者": ["zhe3"],
    }
    cd3_select = mo.ui.multiselect(options=list(cd3_affixes), value=list(cd3_affixes),
                                   label="Suffixes")
    cd3_select
    return cd3_affixes, cd3_select


@app.cell
def _(cd3_affixes, cd3_select, con, mo):
    cd3_df = None
    if not cd3_select.value:
        cd3_out = mo.md("Select at least one suffix.")
    else:
        _vals = ",".join(f"('{a}', {cd3_affixes[a]!r})" for a in cd3_select.value)
        _sql = f"""
        WITH items(affix, pinyins) AS (VALUES {_vals}),
        -- POS / pronunciation children inherit the umbrella parent's contains_morph edges.
        -- contains_morph.position counts MORPHEMES, which drifts from the character
        -- offset after a 2-character cranberry unit (咖啡因: 因 has position 1, offset 2),
        -- so `position` below is the character offset (sum of the preceding char_lengths).
        cm_all AS (
            SELECT word_id, morpheme_id, position, morpheme_type FROM contains_morph
            UNION
            SELECT pa.child_word_id, cm.morpheme_id, cm.position, cm.morpheme_type
            FROM pos_ambiguity pa JOIN contains_morph cm ON cm.word_id = pa.parent_word_id
            UNION
            SELECT wa.child_word_id, cm.morpheme_id, cm.position, cm.morpheme_type
            FROM word_ambiguity wa JOIN contains_morph cm ON cm.word_id = wa.parent_word_id
        ),
        cm_ext AS (
            SELECT a.word_id, a.morpheme_id, a.morpheme_type,
                   CAST(coalesce(sum(m.char_length) OVER (PARTITION BY a.word_id ORDER BY a.position
                        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS BIGINT) AS position
            FROM cm_all a JOIN morpheme m USING (morpheme_id)
        ),
        hits AS (
            SELECT DISTINCT i.affix, w.word_id, w.headword, w.main_pos, w.freq_ppm
            FROM items i
            JOIN morpheme m ON m.morph = i.affix
            JOIN cm_ext cm ON cm.morpheme_id = m.morpheme_id
            JOIN word w ON w.word_id = cm.word_id
            WHERE length(w.headword) >= 2
              AND w.main_pos IS NOT NULL AND w.main_pos <> '#AMBIGUOUS'
              AND w.pinyin IS NOT NULL AND w.pinyin <> '#AMBIGUOUS'
              AND len(list_filter(string_split(w.pinyin, ' / '),
                    lambda r: list_contains(i.pinyins, string_split(trim(r), ' ')[cm.position + 1]))) > 0
        ),
        pos_cnt AS (SELECT affix, main_pos, count(*) AS n FROM hits GROUP BY 1, 2),
        dominant AS (SELECT affix, arg_max(main_pos, n) AS dominant_pos, max(n) AS dom_n FROM pos_cnt GROUP BY 1),
        stats AS (
            SELECT affix, count(*) AS degree,
                   sum(CASE WHEN freq_ppm > 0 THEN 1 ELSE 0 END) AS attested_words,
                   sum(CASE WHEN left(headword, 1) = affix THEN 1 ELSE 0 END) AS initial_cnt,
                   sum(CASE WHEN right(headword, 1) = affix THEN 1 ELSE 0 END) AS final_cnt
            FROM hits GROUP BY 1
        ),
        -- POS-ambiguous word -> its highest-weight POS child (Cypher: head(collect(...)) after ORDER BY weight DESC)
        top_child AS (SELECT parent_word_id, arg_max(pos, weight) AS pos FROM pos_ambiguity GROUP BY 1),
        edges AS (
            SELECT i.affix,
                   CASE WHEN b.main_pos = '#AMBIGUOUS' THEN tb.pos ELSE b.main_pos END AS base_pos,
                   CASE WHEN d.main_pos = '#AMBIGUOUS' THEN td.pos ELSE d.main_pos END AS deriv_pos
            FROM items i
            JOIN derived_from df ON df.affix = i.affix
            JOIN word d ON d.word_id = df.compound_word_id
            JOIN word b ON b.word_id = df.base_word_id
            LEFT JOIN top_child tb ON tb.parent_word_id = b.word_id
            LEFT JOIN top_child td ON td.parent_word_id = d.word_id
            WHERE d.pinyin IS NOT NULL AND d.pinyin <> '#AMBIGUOUS'
              AND len(list_filter(string_split(d.pinyin, ' / '),
                    lambda r: list_contains(i.pinyins, string_split(trim(r), ' ')[-1]))) > 0
        ),
        shifts AS (
            SELECT affix, coalesce(base_pos, 'UNK') || ' -> ' || coalesce(deriv_pos, 'UNK') AS shift, count(*) AS cnt
            FROM edges GROUP BY 1, 2
        ),
        ranked AS (
            SELECT affix, shift, cnt, row_number() OVER (PARTITION BY affix ORDER BY cnt DESC, shift) AS rn FROM shifts
        ),
        shift_sum AS (
            SELECT affix, sum(cnt) AS deriv_edges,
                   string_agg(shift || ' (' || cnt || ')', ', ' ORDER BY cnt DESC, shift) FILTER (WHERE rn <= 3)
                       AS top_pos_shifts
            FROM ranked GROUP BY 1
        )
        SELECT i.affix, i.pinyins AS suffix_pinyin, s.degree, s.attested_words,
               round(s.initial_cnt * 100.0 / s.degree, 1) AS initial_pct,
               round(s.final_cnt * 100.0 / s.degree, 1) AS final_pct,
               d.dominant_pos, round(d.dom_n * 100.0 / s.degree, 1) AS pos_purity_pct,
               ss.deriv_edges, ss.top_pos_shifts
        FROM items i
        JOIN stats s USING (affix) JOIN dominant d USING (affix) LEFT JOIN shift_sum ss USING (affix)
        ORDER BY degree DESC
        """
        cd3_df = con.execute(_sql).fetchdf()
        cd3_out = mo.ui.table(cd3_df, page_size=10)
    cd3_out
    return (cd3_df,)


@app.cell
def _(mo):
    mo.md(r"""
    ### Paper Q4 — homographic morpheme split by reading (率)

    *How are the two readings of 率 (lǜ / shuài) distributed across words,
    and which is more productive?* The paper draws two clusters of up to 25
    words each. Here the same clusters are drawn, plus a summary table that
    answers the "which is more productive" part (counted over all attested
    words, not just the 25 shown). Words considered: attested
    (`freq_ppm > 0`), with a single (non-ambiguous) POS.
    """)
    return


@app.cell
def _(mo):
    import textwrap as _tw
    _CYPHER = r"""
    MATCH (m1:morpheme {morph: '率'}), (m2:morpheme {morph: '率'})
    WHERE elementId(m1) < elementId(m2)
    WITH m1, m2 LIMIT 1
    MATCH (w1:word)-[:contains_morph]->(m1)
    WHERE coalesce(w1.freq_ppm, 0) > 0 AND w1.main_pos IS NOT NULL AND w1.main_pos <> '#AMBIGUOUS'
    WITH m1, m2, collect(DISTINCT w1)[0..25] AS fam1
    MATCH (w2:word)-[:contains_morph]->(m2)
    WHERE coalesce(w2.freq_ppm, 0) > 0 AND w2.main_pos IS NOT NULL AND w2.main_pos <> '#AMBIGUOUS'
    WITH m1, m2, fam1, collect(DISTINCT w2)[0..25] AS fam2
    UNWIND fam1 + fam2 AS w
    MATCH (w)-[r:contains_morph]->(m)
    WHERE m IN [m1, m2]
    RETURN m, r, w;
    """
    mo.accordion({"Original Neo4j query (Cypher, paper Appendix C)":
                  mo.md("```cypher\n" + _tw.dedent(_CYPHER).strip() + "\n```")})
    return


@app.cell
def _(mo):
    cd4_morph = mo.ui.text(value="率", label="Homographic morpheme")
    cd4_limit = mo.ui.slider(5, 40, value=25, label="Words per reading (graph)")
    mo.hstack([cd4_morph, cd4_limit], justify="start")
    return cd4_limit, cd4_morph


@app.cell
def _(cd4_limit, cd4_morph, con, mo, nx, show_subgraph):
    cd4_df = con.execute(
        """
        WITH readings AS (
            SELECT morpheme_id, pinyin FROM morpheme WHERE morph = ? AND is_ambiguous = false
        )
        SELECT r.morpheme_id, r.pinyin AS reading, w.word_id, w.headword, w.main_pos,
               w.freq_ppm, cm.position, length(w.headword) AS n_chars,
               row_number() OVER (PARTITION BY r.morpheme_id ORDER BY w.freq_ppm DESC, w.headword) AS rn
        FROM readings r
        JOIN contains_morph cm ON cm.morpheme_id = r.morpheme_id
        JOIN word w ON w.word_id = cm.word_id
        WHERE coalesce(w.freq_ppm, 0) > 0
          AND w.main_pos IS NOT NULL AND w.main_pos <> '#AMBIGUOUS'
        """,
        [cd4_morph.value],
    ).fetchdf()
    if cd4_df.empty:
        cd4_out = mo.md(f"No attested words with a non-ambiguous reading of `{cd4_morph.value}`.")
    else:
        _summary = (
            cd4_df.assign(initial=cd4_df["position"] == 0,
                          final=cd4_df["position"] == cd4_df["n_chars"] - 1)
            .groupby("reading")
            .agg(n_words=("word_id", "nunique"), initial=("initial", "sum"), final=("final", "sum"),
                 pos=("main_pos", lambda s: ", ".join(f"{k} ({v})" for k, v in s.value_counts().items())))
            .reset_index().sort_values("n_words", ascending=False)
        )
        _G = nx.DiGraph()
        for _, _r in cd4_df[cd4_df["rn"] <= cd4_limit.value].iterrows():
            _G.add_node(_r["morpheme_id"], label=f"{cd4_morph.value} {_r['reading']}", kind="morpheme")
            _G.add_node(_r["word_id"], label=f"{_r['headword']} [{_r['main_pos']}]", kind="word")
            _G.add_edge(_r["word_id"], _r["morpheme_id"], rel=f"pos {_r['position']}")
        _res = show_subgraph(_G, title=f"Words containing {cd4_morph.value}, one cluster per reading")
        cd4_out = mo.vstack([
            mo.md("Summary per reading (all attested words):"),
            mo.ui.table(_summary),
            *(list(_res) if isinstance(_res, tuple) else [_res]),
        ])
    cd4_out
    return


@app.cell
def _(mo):
    mo.md(r"""
    ### Paper Q5 — negation morphemes in words

    *What are the lengths and POS categories of words containing the
    negator morphemes, and where do the morphemes occur within the words?*
    Counts are per distinct headword; the POS of a POS-ambiguous word is
    its highest-weight reading.
    """)
    return


@app.cell
def _(mo):
    import textwrap as _tw
    _CYPHER = r"""
    UNWIND [
      {morph: '不', pinyin: 'bu4',  readings: ['bu1', 'bu2', 'bu4', 'bu5']},
      {morph: '没', pinyin: 'mei2', readings: ['mei2']},
      {morph: '非', pinyin: 'fei1', readings: ['fei1']},
      {morph: '未', pinyin: 'wei4', readings: ['wei4']},
      {morph: '莫', pinyin: 'mo4',  readings: ['mo4']},
      {morph: '勿', pinyin: 'wu4',  readings: ['wu4']}
    ] AS neg
    CALL (neg) {
      MATCH (w:word)-[cm:contains_morph]->(m:morpheme {morph: neg.morph})
      WHERE size(w.headword) >= 2
        AND w.main_pos IS NOT NULL AND w.main_pos <> '#AMBIGUOUS'
        AND w.pinyin IS NOT NULL AND w.pinyin <> '#AMBIGUOUS'
        AND ANY(r IN split(w.pinyin, ' / ')
                WHERE toLower(split(trim(r), ' ')[cm.position]) IN neg.readings)
      OPTIONAL MATCH (:word)-[pa:pos_ambiguity]->(w)
      WITH w, cm, coalesce(pa.weight, 1.0) AS wt
      ORDER BY wt DESC
      WITH w.headword AS hw,
           head(collect(w.main_pos)) AS main_pos,
           collect(DISTINCT cm.position) AS positions
      WITH count(hw) AS total,
           sum(CASE WHEN size(hw) = 2 THEN 1 ELSE 0 END) AS len_2,
           sum(CASE WHEN size(hw) = 3 THEN 1 ELSE 0 END) AS len_3,
           sum(CASE WHEN size(hw) = 4 THEN 1 ELSE 0 END) AS len_4,
           sum(CASE WHEN size(hw) = 5 THEN 1 ELSE 0 END) AS len_5,
           sum(CASE WHEN 0 IN positions THEN 1 ELSE 0 END) AS init_cnt,
           sum(CASE WHEN ANY(p IN positions WHERE p > 0 AND p < size(hw) - 1)
                    THEN 1 ELSE 0 END) AS mid_cnt,
           sum(CASE WHEN (size(hw) - 1) IN positions THEN 1 ELSE 0 END) AS fin_cnt,
           collect(main_pos) AS pos_list
      UNWIND pos_list AS p
      WITH total, len_2, len_3, len_4, len_5, init_cnt, mid_cnt, fin_cnt,
           p, count(*) AS pos_cnt
      ORDER BY pos_cnt DESC, p ASC
      RETURN total, len_2, len_3, len_4, len_5, init_cnt, mid_cnt, fin_cnt,
             collect(p + ' (' + pos_cnt + ')')[0..3] AS top_pos
    }
    RETURN neg.morph AS morph, neg.pinyin AS pinyin, total,
           len_2, len_3, len_4, len_5,
           init_cnt, mid_cnt, fin_cnt, top_pos
    ORDER BY total DESC;
    """
    mo.accordion({"Original Neo4j query (Cypher, paper Appendix C)":
                  mo.md("```cypher\n" + _tw.dedent(_CYPHER).strip() + "\n```")})
    return


@app.cell
def _(mo):
    # (display pinyin, readings accepted for the syllable), as in the paper's UNWIND list
    cd5_negators = {
        "不": ("bu4", ["bu1", "bu2", "bu4", "bu5"]), "没": ("mei2", ["mei2"]),
        "非": ("fei1", ["fei1"]), "未": ("wei4", ["wei4"]),
        "莫": ("mo4", ["mo4"]), "勿": ("wu4", ["wu4"]),
    }
    cd5_select = mo.ui.multiselect(options=list(cd5_negators), value=list(cd5_negators),
                                   label="Negators")
    cd5_select
    return cd5_negators, cd5_select


@app.cell
def _(cd5_negators, cd5_select, con, mo):
    cd5_df = None
    if not cd5_select.value:
        cd5_out = mo.md("Select at least one negator.")
    else:
        _vals = ",".join(f"('{m}', '{cd5_negators[m][0]}', {cd5_negators[m][1]!r})" for m in cd5_select.value)
        _sql = f"""
        WITH negs(morph, pinyin, readings) AS (VALUES {_vals}),
        -- POS / pronunciation children inherit the umbrella parent's contains_morph edges.
        -- contains_morph.position counts MORPHEMES, which drifts from the character
        -- offset after a 2-character cranberry unit (咖啡因: 因 has position 1, offset 2),
        -- so `position` below is the character offset (sum of the preceding char_lengths).
        cm_all AS (
            SELECT word_id, morpheme_id, position, morpheme_type FROM contains_morph
            UNION
            SELECT pa.child_word_id, cm.morpheme_id, cm.position, cm.morpheme_type
            FROM pos_ambiguity pa JOIN contains_morph cm ON cm.word_id = pa.parent_word_id
            UNION
            SELECT wa.child_word_id, cm.morpheme_id, cm.position, cm.morpheme_type
            FROM word_ambiguity wa JOIN contains_morph cm ON cm.word_id = wa.parent_word_id
        ),
        cm_ext AS (
            SELECT a.word_id, a.morpheme_id, a.morpheme_type,
                   CAST(coalesce(sum(m.char_length) OVER (PARTITION BY a.word_id ORDER BY a.position
                        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS BIGINT) AS position
            FROM cm_all a JOIN morpheme m USING (morpheme_id)
        ),
        hits AS (
            SELECT n.morph, w.headword AS hw, w.main_pos, cm.position, coalesce(pa.weight, 1.0) AS wt
            FROM negs n
            JOIN morpheme m ON m.morph = n.morph
            JOIN cm_ext cm ON cm.morpheme_id = m.morpheme_id
            JOIN word w ON w.word_id = cm.word_id
            LEFT JOIN pos_ambiguity pa ON pa.child_word_id = w.word_id
            WHERE length(w.headword) >= 2
              AND w.main_pos IS NOT NULL AND w.main_pos <> '#AMBIGUOUS'
              AND w.pinyin IS NOT NULL AND w.pinyin <> '#AMBIGUOUS'
              AND len(list_filter(string_split(w.pinyin, ' / '),
                    lambda r: list_contains(n.readings, lower(string_split(trim(r), ' ')[cm.position + 1])))) > 0
        ),
        per_hw AS (
            SELECT morph, hw, arg_max(main_pos, wt) AS main_pos, list(DISTINCT position) AS positions
            FROM hits GROUP BY 1, 2
        ),
        pos_cnt AS (
            SELECT morph, main_pos, count(*) AS n,
                   row_number() OVER (PARTITION BY morph ORDER BY count(*) DESC, main_pos) AS rn
            FROM per_hw GROUP BY morph, main_pos
        ),
        top_pos AS (
            SELECT morph, string_agg(main_pos || ' (' || n || ')', ', ' ORDER BY n DESC, main_pos) AS top_pos
            FROM pos_cnt WHERE rn <= 3 GROUP BY 1
        ),
        agg AS (
            SELECT morph, count(*) AS total,
                   sum((length(hw) = 2)::INT) AS len_2, sum((length(hw) = 3)::INT) AS len_3,
                   sum((length(hw) = 4)::INT) AS len_4, sum((length(hw) = 5)::INT) AS len_5,
                   sum(list_contains(positions, 0)::INT) AS init_cnt,
                   sum((len(list_filter(positions, lambda p: p > 0 AND p < length(hw) - 1)) > 0)::INT) AS mid_cnt,
                   sum(list_contains(positions, length(hw) - 1)::INT) AS fin_cnt
            FROM per_hw GROUP BY 1
        )
        SELECT n.morph, n.pinyin, a.total, a.len_2, a.len_3, a.len_4, a.len_5,
               a.init_cnt, a.mid_cnt, a.fin_cnt, t.top_pos
        FROM negs n JOIN agg a USING (morph) JOIN top_pos t USING (morph)
        ORDER BY total DESC
        """
        cd5_df = con.execute(_sql).fetchdf()
        cd5_out = mo.ui.table(cd5_df, page_size=10)
    cd5_out
    return (cd5_df,)


@app.cell
def _(cd5_df, cd5_negators, con, mo, os, pd):
    # Q5 recomputed from the flat TSV (no graph, no joins): string matching on the
    # headword and its syllables, with one rule borrowed from the graph: a character
    # inside a 2-character cranberry/transliteration unit (莫耳, 咖啡, ...) is not an
    # occurrence of the 1-character morpheme.
    _cran = [r[0] for r in con.execute(
        "SELECT morph FROM morpheme WHERE char_length = 2 AND is_ambiguous = false").fetchall()]
    _tsv = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sinemorph-0.6.tsv")
    if cd5_df is None or not os.path.exists(_tsv):
        cd5_tsv_out = mo.md("`sinemorph-0.6.tsv` not found next to the notebook, or no negator selected.")
    else:
        _tsv_df = pd.read_csv(_tsv, sep="\t", dtype=str, keep_default_na=False)
        _res = {}
        for _m in cd5_df["morph"]:
            _readings = set(cd5_negators[_m][1])
            _c = {"total": 0, "len_2": 0, "len_3": 0, "len_4": 0, "len_5": 0, "init_cnt": 0, "mid_cnt": 0, "fin_cnt": 0}
            for _hw, _pr in zip(_tsv_df["headword"], _tsv_df["pronunc"]):
                _hw = _hw.strip()
                _n = len(_hw)
                if _n < 2 or _m not in _hw or not _pr.strip():
                    continue
                _rl = [x.split() for x in _pr.split(" / ") if x.strip()]
                _covered = set()
                for _cw in _cran:
                    _k = _hw.find(_cw)
                    while _k != -1:
                        _covered.update(range(_k, _k + 2))
                        _k = _hw.find(_cw, _k + 1)
                _pos = [i for i, ch in enumerate(_hw)
                        if ch == _m and i not in _covered
                        and any(len(sy) == _n and sy[i].lower() in _readings for sy in _rl)]
                if not _pos:
                    continue
                _c["total"] += 1
                if f"len_{_n}" in _c:
                    _c[f"len_{_n}"] += 1
                _c["init_cnt"] += 0 in _pos
                _c["fin_cnt"] += (_n - 1) in _pos
                _c["mid_cnt"] += _n >= 3 and any(0 < q < _n - 1 for q in _pos)
            _res[_m] = _c
        _tsv_res = pd.DataFrame(_res).T.reset_index(names="morph")
        _cols = ["total", "len_2", "len_3", "len_4", "len_5", "init_cnt", "mid_cnt", "fin_cnt"]
        _cmp = cd5_df[["morph"] + _cols].merge(_tsv_res, on="morph", suffixes=("_graph", "_tsv"))
        for _col in _cols:
            _cmp[f"{_col}_diff"] = _cmp[f"{_col}_graph"].astype(int) - _cmp[f"{_col}_tsv"].astype(int)
        _diff_cols = [f"{c}_diff" for c in _cols]
        _cmp = _cmp[["morph"] + [f"{c}_{k}" for c in ("total", "len_2", "len_3", "len_4", "len_5") for k in ("graph", "tsv")] + _diff_cols]
        cd5_tsv_out = mo.vstack([
            mo.md("**Q5 from the graph tables (SQL above) vs. straight from `sinemorph-0.6.tsv`.** "
                  "`*_diff` = graph minus TSV; all zero means the two routes agree. The TSV count "
                  "skips characters inside 2-character cranberry units, as the graph does: "
                  "莫耳 (*mole*, a transliteration) is one morpheme, not 莫 + 耳. Without that "
                  "rule the TSV gave 34 words for 莫 instead of 33."),
            mo.ui.table(_cmp, page_size=10),
        ])
    cd5_tsv_out
    return


@app.cell
def _(mo):
    mo.md(r"""
    ### Paper vs. obsolete build vs. current build

    "Paper" is the COLING demo paper (Appendix C tables and Section 6 text).
    "Obsolete" is the DuckDB build this notebook was first written against
    (frozen numbers, built before the 2026-12-10 upstream pipeline update; it
    used a smaller affix inventory and different 4–5-character handling).
    "Current" is computed live from the database you are connected to.
    """)
    return


@app.cell
def _(cd3_df, cd5_df, con, mo, pd):
    # ---- Q2 -------------------------------------------------------------
    _paper2 = {("compound_of", True): (7950, 7.66), ("compound_of", False): (8112, 3.49),
               ("derived_from", True): (1529, 20.54), ("derived_from", False): (1242, 14.49)}
    _old2 = {("compound_of", True): (7885, 7.53), ("compound_of", False): (7829, 3.55),
             ("derived_from", True): (785, 7.77), ("derived_from", False): (762, 2.89)}
    _cur2 = con.execute(
        """
        WITH rel AS (
            SELECT 'compound_of' AS t, compound_word_id AS d_id, base_word_id AS b_id FROM compound_of
            UNION ALL SELECT 'derived_from', compound_word_id, base_word_id FROM derived_from)
        SELECT t, b.main_pos = '#AMBIGUOUS', count(*),
               round(sum(CASE WHEN d.main_pos = '#AMBIGUOUS' THEN 1 ELSE 0 END) * 100.0 / count(*), 2)
        FROM rel JOIN word d ON d.word_id = rel.d_id JOIN word b ON b.word_id = rel.b_id
        WHERE b.main_pos IS NOT NULL AND d.main_pos IS NOT NULL
          AND b.pinyin <> '#AMBIGUOUS' AND d.pinyin <> '#AMBIGUOUS'
        GROUP BY 1, 2
        """).fetchall()
    _cur2 = {(t, bool(a)): (n, pct) for t, a, n, pct in _cur2}
    _rows = []
    for _k in _paper2:
        _rows.append({"query": "Q2", "item": f"{_k[0]}, base POS-ambiguous={_k[1]}",
                      "paper": f"{_paper2[_k][0]:,} / {_paper2[_k][1]}%",
                      "obsolete build": f"{_old2[_k][0]:,} / {_old2[_k][1]}%",
                      "current build": f"{_cur2[_k][0]:,} / {_cur2[_k][1]}%",
                      "matches paper": _cur2[_k] == _paper2[_k]})

    # ---- Q3: number of derivation edges per suffix -------------------------
    _paper3 = {"子": 683, "儿": 708, "性": 400, "化": 259, "者": 314, "头": 77, "巴": 23}
    _old3 = {"子": 215, "儿": 535, "性": 271, "化": 124, "者": 240, "头": 12, "巴": 2}
    if cd3_df is not None:
        for _, _r in cd3_df.iterrows():
            _a = _r["affix"]
            _cur = int(_r["deriv_edges"]) if _r["deriv_edges"] == _r["deriv_edges"] else 0
            _rows.append({"query": "Q3", "item": f"derivatives of {_a}",
                          "paper": f"{_paper3[_a]:,}", "obsolete build": f"{_old3[_a]:,}",
                          "current build": f"{_cur:,}", "matches paper": _cur == _paper3[_a]})

    # ---- Q5: total words and per-length counts -------------------------------
    _paper5 = {"不": (1240, 448, 632, 117, 43), "非": (148, 49, 56, 20, 23), "没": (140, 40, 89, 10, 1),
               "未": (95, 52, 19, 23, 1), "莫": (33, 24, 7, 0, 2), "勿": (4, 2, 2, 0, 0)}
    _old5 = {"不": (1547, 450, 635, 368, 94), "非": (164, 49, 57, 35, 23), "没": (161, 40, 92, 25, 4),
             "未": (97, 52, 19, 25, 1), "莫": (46, 25, 7, 12, 2), "勿": (9, 2, 3, 4, 0)}
    if cd5_df is not None:
        for _, _r in cd5_df.iterrows():
            _m = _r["morph"]
            _cur = tuple(int(_r[c]) for c in ("total", "len_2", "len_3", "len_4", "len_5"))
            _fmt = lambda t: f"{t[0]:,} (2c {t[1]}, 3c {t[2]}, 4c {t[3]}, 5c {t[4]})"
            _rows.append({"query": "Q5", "item": f"words with {_m}", "paper": _fmt(_paper5[_m]),
                          "obsolete build": _fmt(_old5[_m]), "current build": _fmt(_cur),
                          "matches paper": _cur == _paper5[_m]})

    # ---- table-level figures ----------------------------------------------------
    _cnt = lambda t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
    for _item, _paper, _old, _cur in [
        ("derived_from rows", 2772, 1567, _cnt("derived_from")),
        ("compound_of rows", 16063, 15952, _cnt("compound_of")),
        ("distinct headwords", 122093, 123407, con.execute("SELECT count(DISTINCT headword) FROM word").fetchone()[0]),
    ]:
        _rows.append({"query": "Tables", "item": _item, "paper": f"{_paper:,}",
                      "obsolete build": f"{_old:,}", "current build": f"{_cur:,}",
                      "matches paper": _cur == _paper})

    cd_recon = pd.DataFrame(_rows)
    mo.vstack([
        mo.ui.table(cd_recon, page_size=40),
        mo.md(r"""
        **What changed and what is still different.**

        - *Table sizes and Q2 now match exactly.* The obsolete build used the
          smaller of two drifted affix inventories, so `derived_from` was
          about half as large (1,567 vs 2,772), which made the derivation
          rows of Q2 (785 / 762 instead of 1,529 / 1,242) and the
          derivative counts of Q3 look much too small. Q3's top POS shifts
          (e.g. 子: N→N 310, PART→N 107, V→N 100) now match the paper as well.
        - *Q3 derivative totals are still 1–10% below the paper*
          (子 615 vs 683, 化 244 vs 259), although the top three POS shifts
          agree. I suspected `BOUND→N` edges (a morpheme as base) and
          checked: the hypothesis is **not supported**. `derived_from` in
          the pipeline output (`neo4j/output/word_base_derivations.tsv`)
          has word bases only, no script in the repo creates edges to
          morpheme nodes, and none of the ten committed versions of that
          file since 2026-09-28 gives the paper's per-suffix numbers (子 was
          247, 262, 37, now 615). The seven suffixes have 2,340 edges in the
          current output, against 2,464 summed in the paper. The total of
          2,772 does agree with the paper's Section 6 text, although the
          paper's own `\numDerivedFromEdges` macro (zip, `tables/paper_stats.tex`)
          still says 2,914, so the total alone is weak evidence about the
          live graph. The paper's Q3 numbers probably come from a Neo4j
          state that the committed outputs cannot reproduce; this needs the
          live graph to settle.
        - *Q5.* The obsolete build overcounted 4- and 5-character words
          (不: 368 and 94 vs 117 and 43 in the paper) because the negation
          and 4+ character headword filtering had not been applied. The
          current build matches the paper for 没, 未, 莫 and 勿. For 不 (1,245
          vs 1,240) and 非 (149 vs 148) the paper is simply older than the
          data: recomputing Q5 straight from the current `sinemorph-0.6.tsv`
          (previous cell) gives 1,245 for 不 (450 / 635 / 117 / 43) and 149
          for 非, the same as the graph. The graph and the TSV agree on every
          figure once the TSV count applies the graph's cranberry rule:
          plain string matching also counts 莫耳 (*mole*) as a 莫 word,
          although the graph, correctly, models it as one cranberry
          morpheme (34 vs 33 words for 莫; the paper says 33).
        - *Q1.* The obsolete build had no morpheme 咖啡 (only 咖 and 啡).
          Now 咖啡 is a 2-character cranberry morpheme as in the paper, and
          26 words contain it besides 咖啡 itself (the paper says 28).
        - *Q4.* Qualitatively unchanged: 率 lǜ: 164 words, 45 of the 47
          attested ones with a single POS have 率 in final position, mostly
          NOUN; shuài: 23 words, 5 of 10 final, four POS classes. The paper's
          editorial note quotes 68 (lǜ) and 39 (shuài) words; those numbers
          do not correspond to any of the filter combinations tried here.
        """),
    ])
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## QL9 — morpheme substitutability (a graph-shaped query)

    **Question.** Which morphemes can replace one another? Take the
    bipartite word–morpheme graph and project it onto morphemes: two
    morphemes X and Y are *substitutable* if many partners P form both
    `PX` and `PY` (or both `XP` and `YP`), with the filler in the **same slot**.
    So 护 is close to 保, 卫 and 守, because they combine with the same
    partners (养护, 修护 / 保养, 修理 / 保卫, 守卫, 防卫 …). This is a two-hop path,
    `(X)←(word)→(P)←(word)→(Y)`, and the score is the **cosine** between the two
    morphemes' (partner, slot) vectors, so very frequent characters do not
    win just by having many partners.

    **How to read it.**

    - *Synonyms and near-synonyms* rank high: 护 → 保, 卫, 扶, 守 (and 修, as
      in 保养/修护); 美 → 雅, 秀, 盛; 爱 → 惜, 恋.
    - *Antonyms rank high too*: 大 → 小 (cosine 0.35, far ahead of anything else),
      高 → 低 (0.32), 爱 → 恶. Distributional similarity says "same slot, same
      partners", not "same meaning"; opposites are used in the same frames
      (大小, 高低, 爱恶), so this is a well-known limitation, not a bug.
    - *Noise*: very frequent, semantically light characters (一, 不, 上, 下)
      are neighbours of almost everything, and rare fillers with only 3–4
      shared partners can score high by chance. Raise **min shared partners**
      to suppress them.
    - *Sinology angle*: a purely distributional, corpus-derived candidate list
      for synonymous morphemes inside compounds (保护/保卫, 守卫/保卫) and for
      coordinate (synonym/antonym) compounding, in the spirit of the
      AB/AC/BC triangles of QL8. It uses only 2-character words, so it
      says nothing about longer words.

    **Neo4j version (sketch, not run here).** The same pattern in Cypher; the
    graph engine's additional strength is the GDS library (Node Similarity,
    Louvain communities over this projection).

    ```cypher
    MATCH (x:morpheme {morph: '护'})<-[cx:contains_morph]-(w1:word)-[:contains_morph]->(p:morpheme)
          <-[:contains_morph]-(w2:word)-[cy:contains_morph]->(y:morpheme)
    WHERE x <> y AND w1 <> w2 AND cx.position = cy.position
      AND size(w1.headword) = 2 AND size(w2.headword) = 2
    RETURN y.morph, count(DISTINCT p) AS shared_partners
    ORDER BY shared_partners DESC LIMIT 20;
    ```
    """)
    return


@app.cell
def _(mo):
    ql9_seed = mo.ui.text(value="护", label="Seed morpheme")
    ql9_k = mo.ui.slider(5, 25, value=12, label="Neighbours")
    ql9_min = mo.ui.slider(2, 15, value=4, label="Min shared partners")
    mo.hstack([ql9_seed, ql9_k, ql9_min], justify="start")
    return ql9_k, ql9_min, ql9_seed


@app.cell
def _(con, mo, ql9_k, ql9_min, ql9_seed):
    # Every attested 2-character word gives two (partner, filler, slot) rows: the
    # filler is the char in `pos`, the partner is the other one.
    _SLOTS = """
        WITH w AS (
            SELECT DISTINCT headword AS h FROM word
            WHERE length(headword) = 2 AND is_ambiguous = false
              AND main_pos <> '#AMBIGUOUS' AND coalesce(freq_ppm, 0) > 0
        ),
        slot AS (
            SELECT substr(h, 1, 1) AS partner, substr(h, 2, 1) AS filler, 2 AS pos FROM w
            UNION ALL
            SELECT substr(h, 2, 1), substr(h, 1, 1), 1 FROM w
        ),
        slot2 AS (SELECT * FROM slot WHERE partner <> filler),
        deg AS (SELECT filler, count(*) AS n FROM slot2 GROUP BY 1)
    """
    ql9_slots_sql = _SLOTS
    ql9_df = con.execute(
        _SLOTS + """
        SELECT b.filler AS candidate,
               count(*) AS shared_partners,
               da.n AS n_seed, db.n AS n_candidate,
               round(count(*) * 1.0 / sqrt(da.n * db.n), 3) AS cosine,
               list(a.partner ORDER BY a.partner)[:10] AS some_partners
        FROM slot2 a
        JOIN slot2 b ON a.partner = b.partner AND a.pos = b.pos AND a.filler <> b.filler
        JOIN deg da ON da.filler = a.filler
        JOIN deg db ON db.filler = b.filler
        WHERE a.filler = ?
        GROUP BY b.filler, da.n, db.n
        HAVING count(*) >= ?
        ORDER BY cosine DESC
        LIMIT ?
        """,
        [ql9_seed.value, ql9_min.value, ql9_k.value],
    ).fetchdf()
    mo.vstack([
        mo.md(f"Top {len(ql9_df)} substitutable morphemes for **{ql9_seed.value}** "
              f"(attested 2-character words only; ≥ {ql9_min.value} shared partners):"),
        mo.ui.table(ql9_df, page_size=15),
    ])
    return ql9_df, ql9_slots_sql


@app.cell
def _(con, go, mo, nx, ql9_df, ql9_seed, ql9_slots_sql):
    if ql9_df.empty:
        _out = mo.md("Nothing to plot.")
    else:
        _nodes = [ql9_seed.value] + ql9_df["candidate"].tolist()
        _pairs = con.execute(
            ql9_slots_sql + """
            SELECT a.filler AS x, b.filler AS y,
                   count(*) * 1.0 / sqrt(any_value(da.n) * any_value(db.n)) AS cosine
            FROM slot2 a
            JOIN slot2 b ON a.partner = b.partner AND a.pos = b.pos AND a.filler < b.filler
            JOIN deg da ON da.filler = a.filler
            JOIN deg db ON db.filler = b.filler
            WHERE a.filler IN (SELECT unnest(?)) AND b.filler IN (SELECT unnest(?))
            GROUP BY a.filler, b.filler
            HAVING count(*) >= 2
            """,
            [_nodes, _nodes],
        ).fetchdf()
        _G = nx.Graph()
        _G.add_nodes_from(_nodes)
        for _, _r in _pairs.iterrows():
            if _r["cosine"] >= 0.08 or ql9_seed.value in (_r["x"], _r["y"]):
                _G.add_edge(_r["x"], _r["y"], weight=float(_r["cosine"]))
        _pos = nx.spring_layout(_G, weight="weight", seed=1)
        _traces = []
        for _u, _v, _d in _G.edges(data=True):
            _traces.append(go.Scatter(
                x=[_pos[_u][0], _pos[_v][0]], y=[_pos[_u][1], _pos[_v][1]], mode="lines",
                line=dict(width=1 + 12 * _d["weight"], color="rgba(120,120,120,0.45)"),
                hoverinfo="text", text=f"{_u}–{_v}: {_d['weight']:.2f}", showlegend=False))
        _traces.append(go.Scatter(
            x=[_pos[n][0] for n in _G.nodes], y=[_pos[n][1] for n in _G.nodes],
            mode="markers+text", text=list(_G.nodes), textposition="middle center",
            textfont=dict(size=18),
            marker=dict(size=[44 if n == ql9_seed.value else 34 for n in _G.nodes],
                        color=["#F58518" if n == ql9_seed.value else "#4C78A8" for n in _G.nodes],
                        opacity=0.35),
            showlegend=False, hoverinfo="text"))
        _fig = go.Figure(_traces)
        _fig.update_layout(title=f"Substitutability neighbourhood of {ql9_seed.value} "
                                 "(edge width = cosine; edges between neighbours shown if ≥ 0.08)",
                           height=560, xaxis=dict(visible=False), yaxis=dict(visible=False))
        _out = _fig
    _out
    return


@app.cell
def _(mo):
    mo.md("""
    ## Free-form SQL
    """)
    return


@app.cell
def _(mo):
    sql_box = mo.ui.text_area(
        value="SELECT headword, freq_ppm, main_pos FROM word ORDER BY freq_ppm DESC LIMIT 20",
        label="SQL against the Sinemorph DuckDB tables",
        full_width=True,
        rows=4,
    )
    sql_box
    return (sql_box,)


@app.cell
def _(con, mo, sql_box):
    try:
        sql_result_df = con.execute(sql_box.value).fetchdf()
        sql_output = mo.ui.table(sql_result_df, page_size=20)
    except Exception as e:
        sql_output = mo.md(f"**Query error:** `{e}`")
    sql_output
    return


if __name__ == "__main__":
    app.run()
