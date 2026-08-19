# LLM Pinyin Extraction Benchmark Results

We evaluated candidate LLM models from `https://llm.ai.e-infra.cz/v1/chat/completions` on predicting CEDICT-formatted Pinyin for multi-character Chinese headwords against ground-truth dictionary entries (`sinemorph_0.5_cedict.tsv`).

**Selected Model**: **`deepseek-v4-flash`** (Tied for highest accuracy at 80.00% with sentence context, while being 15x faster and format-compliant).

---

## Benchmark Results

| Model Name | Accuracy (Without Context) | Accuracy (With Sentence Context) | Context Delta | Avg Latency | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`deepseek-v4-flash`** | **76.00%** | **80.00%** | +4.00% | 0.317s | **SELECTED MODEL**: High accuracy & fast (Direct completion) |
| **`glm-5.2`** | **84.00%** | **80.00%** | -4.00% | 5.072s | High accuracy, but ~15x slower (Thinking overhead) |
| **`qwen3.5-122b`** | **56.00%** | **64.00%** | +8.00% | 0.376s | Fast, lower overall accuracy |
