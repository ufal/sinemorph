#!/usr/bin/env python3

import pandas as pd
import matplotlib.pyplot as plt
import sys

if len(sys.argv) != 2:
    print(f"Usage: {sys.argv[0]} FILE.tsv")
    sys.exit(1)

filename = sys.argv[1]

# načti první sloupec (ať už má nebo nemá hlavičku)
df = pd.read_csv(
    filename,
    sep="\t",
    header=None,
    names=["label"]
)

classes = [1, 2, 3, 4]

fractions = [0.1 * i for i in range(1, 11)]

rows = []

for f in fractions:
    n = max(1, int(len(df) * f))

    counts = (
        df.iloc[:n]["label"]
        .value_counts(normalize=True)
    )

    rows.append([
        counts.get(c, 0.0)
        for c in classes
    ])

result = pd.DataFrame(
    rows,
    columns=[f"class_{c}" for c in classes],
    index=[f"{int(f*100)}%" for f in fractions]
)

ax = result.plot(
    kind="bar",
    stacked=True,
    figsize=(10, 5)
)

ax.set_xlabel("Prvních n řádků")
ax.set_ylabel("Podíl třídy")
ax.set_ylim(0, 1)
ax.set_title("Distribuce tříd v prefixech souboru")
ax.legend(title="Třída")

plt.tight_layout()
plt.savefig("class_distribution.png", dpi=300)
plt.show()