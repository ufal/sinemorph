#!/usr/bin/env python3

import json
import sys
import joblib
import pandas as pd

if len(sys.argv) != 3:
    print(f"Usage: {sys.argv[0]} TEST.tsv MODEL.joblib", file=sys.stderr)
    sys.exit(1)

pipeline = joblib.load(sys.argv[2])

rows = []
originals = []

with open(sys.argv[1], encoding="utf-8") as f:
    for line in f:
        fields = line.rstrip("\n").split("\t")
        word = fields[0]
        feat_json = fields[1]

        feats = json.loads(feat_json)
        rows.append(feats)
        originals.append(fields)

X = pd.DataFrame(rows)

predictions = pipeline.predict(X)

for fields, pred in zip(originals, predictions):
    print("\t".join(fields + [f"{pred:.3f}"]))