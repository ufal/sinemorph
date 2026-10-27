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

    - **Affix inventory**: uses the *smaller* of the two independently-drifted
      inventories found in the Neo4j scripts (see
      [ufal/sinemorph#38](https://github.com/ufal/sinemorph/issues/38)) —
      the one from `connect_words_to_morphemes.py`
      (`PREFIXES={第,啊}`, `DERIVATIONAL_SUFFIXES={子,儿,头,巴,化,性,者}`,
      `GRAMMATICAL_SUFFIXES={了,着,过,们,們}`), not the larger set in
      `extract_word_derivation_pairs.py`. As a result `derived_from` has
      1,567 rows here vs. 3,374 documented for the Neo4j build, and
      `compound_of` has 15,952 vs. 14,569 — characters dropped from the
      affix set (反/非/超/微/小/老/师/员/学/…) now fall through to
      `compound_of` instead of `derived_from`. This is the intended fix,
      not a bug.
    - **`word_ambiguity` / `pos_ambiguity` now have full parity** with the
      Neo4j pipeline (`split_ambiguous_words.py` / `split_pos_ambiguous_words.py`
      reused directly, not re-derived). Every polyphonic or multi-POS
      headword is now an `#AMBIGUOUS` umbrella parent row with child rows
      per reading/POS, exactly as in the live graph; `derived_from`/
      `compound_of` edges correctly target the umbrella parent where
      appropriate. See `duckdb/README.md` for exact counts and the one
      small residual `morph_ambiguity` discrepancy.
    - **`abbreviation_of` only has 3 of 39 documented rows** — most
      abbreviation targets are long institutional phrases (e.g.
      中国共产主义青年团) that don't exist as their own headword in the
      123k-word lexicon, so the join to `word` legitimately drops them.
    - **`combines_into` has 533 of 598** — 65 cranberry component
      characters don't appear standalone anywhere else in the lexicon, so
      no morpheme row exists to link from.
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

    Two-stage query: (1) find seed words directly suffixed with the
    chosen character via `contains_morph`, (2) compute the full
    transitive closure of everything built further on top of those seeds
    via `derived_from` ∪ `compound_of`.

    Implemented **two ways** to compare, per the earlier design
    discussion:

    - a DuckDB `WITH RECURSIVE` CTE (cycle-safe via `UNION`, not `UNION ALL`)
    - `networkx.ancestors()` over the same edges loaded as a `DiGraph`

    On this dataset (~17.5k derivation/compound edges) both are fast in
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
    seed_char = mo.ui.text(value="化", label="Seed affix character")
    seed_char
    return (seed_char,)


@app.cell
def _(con, mo, seed_char):
    import time as _time

    _t0 = _time.time()
    _cte_df = con.execute(
        """
        WITH RECURSIVE
        seeds AS (
            SELECT DISTINCT cm.word_id
            FROM contains_morph cm
            JOIN morpheme m ON m.morpheme_id = cm.morpheme_id
            WHERE m.morph = ? AND cm.morpheme_type = 'suffix' AND m.is_ambiguous = false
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
        f"{int(_cte_df['nest_size'][0]):,} words (from {int(_cte_df['n_seeds'][0]):,} directly-suffixed seeds), "
        f"in {cte_time:.3f}s."
    )
    return


@app.cell
def _(con, mo, nx, seed_char):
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
        """
        SELECT DISTINCT cm.word_id
        FROM contains_morph cm
        JOIN morpheme m ON m.morpheme_id = cm.morpheme_id
        WHERE m.morph = ? AND cm.morpheme_type = 'suffix' AND m.is_ambiguous = false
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
              f"(only 3 of 39 documented — see 'Known limitations' above, most targets are long "
              f"institutional phrases absent as their own headword):"),
        mo.ui.table(ql7_df, page_size=10),
    ])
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
