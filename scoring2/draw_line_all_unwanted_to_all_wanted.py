#!/usr/bin/env python3

import pandas as pd
import matplotlib.pyplot as plt
import sys

if len(sys.argv) != 2:
    print(f"Usage: {sys.argv[0]} FILE.tsv")
    sys.exit(1)

filename = sys.argv[1]

# jeden sloupec s třídami
df = pd.read_csv(
    filename,
    sep="\t",
    header=None,
    names=["label"]
)

fractions = [i / 20 for i in range(1, 21)]

x_values = []
ratios = []

for f in fractions:
    n = max(1, int(len(df) * f))

    counts = df.iloc[:n]["label"].value_counts()

    high = counts.get(3, 0) + counts.get(4, 0)
    low = counts.get(1, 0) + counts.get(2, 0)

    # ochrana proti dělení nulou
    ratio = high / low if low > 0 else None

    x_values.append(int(f * 100))
    ratios.append(ratio)

plt.figure(figsize=(10, 5))

plt.plot(
    x_values,
    ratios,
    marker="o"
)

plt.xlabel("Prvních n řádků souboru (%)")
plt.ylabel("(třída 3 + třída 4) / (třída 1 + třída 2)")
plt.title("Poměr vyšších a nižších tříd v prefixech souboru")

plt.grid(True)
plt.tight_layout()

plt.savefig("class_ratio_prefixes.png", dpi=300)
plt.show()