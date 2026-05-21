#!/usr/bin/env python3
import os
import pandas as pd
import numpy as np

def main():
    used_in_path = "data/morphemes/used_in_morphs_with_similarity.tsv"
    compound_path = "data/morphemes/compound_words_with_similarity.tsv"

    if not os.path.exists(used_in_path):
        print(f"Error: {used_in_path} does not exist.")
        return
    if not os.path.exists(compound_path):
        print(f"Error: {compound_path} does not exist.")
        return

    # Load data
    df_used = pd.read_csv(used_in_path, sep="\t")
    df_comp = pd.read_csv(compound_path, sep="\t")

    # Clean out zero/missing values (e.g. self-repetitions like "丁丁" where alter sim is 0.0)
    bound_sims = df_used["bound morph cosine sim"].dropna()
    alter_sims = df_used["alter morph cosine sim"].dropna()
    alter_sims_nonzero = alter_sims[alter_sims > 0.0]

    comp_char1 = df_comp["char1_cosine_sim"].dropna()
    comp_char2 = df_comp["char2_cosine_sim"].dropna()
    # Pool free morpheme similarities
    free_sims = pd.concat([comp_char1, comp_char2], ignore_index=True)

    print("======================================================================")
    # 1. Descriptive statistics helper
    def get_stats(series):
        return {
            "Count": len(series),
            "Mean": series.mean(),
            "Median": series.median(),
            "Std Dev": series.std(),
            "Min": series.min(),
            "Max": series.max()
        }

    stats_bound = get_stats(bound_sims)
    stats_alter = get_stats(alter_sims_nonzero)
    stats_char1 = get_stats(comp_char1)
    stats_char2 = get_stats(comp_char2)
    stats_free = get_stats(free_sims)

    summary_df = pd.DataFrame({
        "Bound Morphemes (in Bound Compounds)": stats_bound,
        "Alternative Morphemes (in Bound Compounds)": stats_alter,
        "Char 1 (Free Compounds)": stats_char1,
        "Char 2 (Free Compounds)": stats_char2,
        "Pooled Free Morphemes (Free Compounds)": stats_free
    }).T
    
    print("DESCRIPTIVE STATISTICS:")
    print(summary_df.round(5).to_string())
    print("======================================================================")

    # 2. Hypothesis Testing: Welch's t-test
    # We compare Bound Morpheme Similarity vs. Pooled Free Morpheme Similarity
    print("HYPOTHESIS TEST: Are bound morpheme similarities measurably different from free morphemes?")
    
    try:
        from scipy import stats
        t_stat, p_val = stats.ttest_ind(bound_sims, free_sims, equal_var=False)
        u_stat, u_p_val = stats.mannwhitneyu(bound_sims, free_sims, alternative='two-sided')
        has_scipy = True
    except ImportError:
        # Manual Welch's t-test fallback
        n1, n2 = len(bound_sims), len(free_sims)
        m1, m2 = bound_sims.mean(), free_sims.mean()
        v1, v2 = bound_sims.var(ddof=1), free_sims.var(ddof=1)
        
        se = np.sqrt(v1/n1 + v2/n2)
        t_stat = (m1 - m2) / se
        # Welch-Satterthwaite degrees of freedom
        df = (v1/n1 + v2/n2)**2 / ((v1/n1)**2 / (n1 - 1) + (v2/n2)**2 / (n2 - 1))
        
        # Simple normal approximation for very large degrees of freedom
        import math
        # Standard normal two-tailed p-value
        p_val = 2 * (1 - stats_norm_cdf(abs(t_stat))) if 'stats_norm_cdf' in globals() else None
        has_scipy = False

    if has_scipy:
        print(f"Welch's t-test result:")
        print(f"  t-statistic: {t_stat:.5f}")
        print(f"  p-value:     {p_val:.5e}")
        print(f"Mann-Whitney U test result:")
        print(f"  U-statistic: {u_stat:.1f}")
        print(f"  p-value:     {u_p_val:.5e}")
    else:
        print(f"Welch's t-test (Manual approximation):")
        print(f"  t-statistic: {t_stat:.5f}")
        print(f"  Approximate p-value (standard normal): {2 * (1.0 - normal_cdf(abs(t_stat))):.5e}")

    print("======================================================================")

def normal_cdf(x):
    # Standard normal CDF approximation
    return 0.5 * (1.0 + erf(x / np.sqrt(2.0)))

def erf(x):
    # Abramowitz and Stegun formula 7.1.26
    sign = 1 if x >= 0 else -1
    x = abs(x)
    p = 0.3275911
    a1 = 0.254829592
    a2 = -0.284496736
    a3 = 1.421413741
    a4 = -1.453152027
    a5 = 1.061405429
    t = 1.0 / (1.0 + p * x)
    y = 1.0 - (((((a5 * t + a4) * t) + a3) * t + a2) * t + a1) * t * np.exp(-x * x)
    return sign * y

if __name__ == "__main__":
    main()
