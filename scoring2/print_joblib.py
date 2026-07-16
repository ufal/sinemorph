#!/usr/bin/env python3

import joblib
import pandas as pd

model = joblib.load("model.joblib")

rf = model.named_steps["rf"]
prep = model.named_steps["prep"]

# názvy feature po one-hot encodingu
feature_names = prep.get_feature_names_out()

# důležitosti
importances = rf.feature_importances_

df = pd.DataFrame({
    "feature": feature_names,
    "importance": importances
})

df = df.sort_values(
    "importance",
    ascending=False
)

print(df.to_string(index=False))