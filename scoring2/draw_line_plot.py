#!/usr/bin/env python3

import pandas as pd
import matplotlib.pyplot as plt
import sys

if len(sys.argv) != 2:
    print(f"Usage: {sys.argv[0]} FILE.tsv")
    sys.exit(1)

filename = sys.argv[1]

# jeden sloupec, bez ohledu na jeho název
df = pd.read_csv(
    filename,
    sep="\t",
    header=None,
    names=["label"]
)

classes = [1, 2, 3, 4]

# 5%, 10%, ..., 100%
fractions = [i / 20 for i in range(1, 21)]

data = []

for f in fractions:
    n = max(1, int(len(df) * f))

    counts = (
        df.iloc[:n]["label"]
        .value_counts()
    )

    data.append([
        counts.get(c, 0)
        for c in classes
    ])

result = pd.DataFrame(
    data,
    columns=[f"class_{c}" for c in classes],
    index=[f"{int(f*100)}%" for f in fractions]
)

# line plot
ax = result.plot(
    kind="line",
    marker="o",
    figsize=(10, 5)
)

ax.set_xlabel("Prvních n řádků souboru")
ax.set_ylabel("Počet instancí")
ax.set_title("Kumulativní počty tříd v prefixech souboru")

ax.legend(title="Třída")
ax.grid(True)

plt.tight_layout()
plt.savefig("class_counts_prefixes.png", dpi=300)
plt.show()