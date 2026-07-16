#!/usr/bin/env python3

import json
import sys
import joblib
import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.ensemble import RandomForestRegressor


if len(sys.argv) != 3:
    print(f"Usage: {sys.argv[0]} TRAIN.tsv MODEL.joblib", file=sys.stderr)
    sys.exit(1)

rows = []

with open(sys.argv[1], encoding="utf-8") as f:
    for line in f:
        word, feat_json, score = line.rstrip("\n").split("\t")
        feats = json.loads(feat_json)
        feats["score"] = float(score)
        rows.append(feats)

df = pd.DataFrame(rows)

X = df.drop(columns=["score"])
y = df["score"]

categorical = [c for c in X.columns if c.startswith("cat_")]
numeric = [c for c in X.columns if c.startswith(("bin_", "num_"))]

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

pipeline.fit(X, y)

joblib.dump(pipeline, sys.argv[2])