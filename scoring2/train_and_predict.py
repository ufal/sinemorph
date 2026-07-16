#!/usr/bin/env python3

import json
import sys
import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.ensemble import RandomForestRegressor


def read_file(filename, has_score):
    """Read TSV file."""
    rows = []
    originals = []

    with open(filename, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            fields = line.split("\t")

            if has_score:
                if len(fields) != 3:
                    raise ValueError(f"Expected 3 columns in {filename}")
                word, feat_json, score = fields
            else:
                if len(fields) != 3:
                    raise ValueError(f"Expected 3 columns in {filename}")
                word, feat_json, score = fields

            feats = json.loads(feat_json)
            rows.append(feats)
            originals.append(fields)

            if has_score:
                rows[-1]["score"] = float(score)

    return pd.DataFrame(rows), originals


if len(sys.argv) != 3:
    print(f"Usage: {sys.argv[0]} TRAIN.tsv TEST.tsv", file=sys.stderr)
    sys.exit(1)

train_df, _ = read_file(sys.argv[1], has_score=True)
test_df, test_rows = read_file(sys.argv[2], has_score=True)

X_train = train_df.drop(columns=["score"])
y_train = train_df["score"]

X_test = test_df.drop(columns=["score"])

categorical = [c for c in X_train.columns if c.startswith("cat_")]
numeric = [c for c in X_train.columns if c.startswith(("bin_", "num_"))]

pipeline = Pipeline([
    ("prep", ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore"), categorical),
        ("num", "passthrough", numeric),
    ])),
    ("rf", RandomForestRegressor(
        n_estimators=200,
        random_state=42,
    )),
])

pipeline.fit(X_train, y_train)

predictions = pipeline.predict(X_test)

for fields, pred in zip(test_rows, predictions):
    print("\t".join(fields + [f"{pred:.3f}"]))