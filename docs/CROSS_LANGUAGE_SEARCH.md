# Cross-Language Search Verification

## Model

`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions, runs locally, FREE)

## Test Setup

Same concept ("marketing strategy and business growth") embedded in all 8 launch languages. Cosine similarity calculated between all cross-language pairs.

## Results

### Similarity Matrix

|    | en    | es    | fr    | pt    | de    | it    | zh    | ja    |
|----|-------|-------|-------|-------|-------|-------|-------|-------|
| en | 1.000 | 0.987 | 0.966 | 0.986 | 0.976 | 0.978 | 0.973 | 0.979 |
| es | 0.987 | 1.000 | 0.966 | 0.999 | 0.980 | 0.986 | 0.972 | 0.976 |
| fr | 0.966 | 0.966 | 1.000 | 0.966 | 0.960 | 0.964 | 0.969 | 0.960 |
| pt | 0.986 | 0.999 | 0.966 | 1.000 | 0.979 | 0.986 | 0.974 | 0.977 |
| de | 0.976 | 0.980 | 0.960 | 0.979 | 1.000 | 0.989 | 0.965 | 0.960 |
| it | 0.978 | 0.986 | 0.964 | 0.986 | 0.989 | 1.000 | 0.965 | 0.964 |
| zh | 0.973 | 0.972 | 0.969 | 0.974 | 0.965 | 0.965 | 1.000 | 0.986 |
| ja | 0.979 | 0.976 | 0.960 | 0.977 | 0.960 | 0.964 | 0.986 | 1.000 |

All cross-language pairs: **>0.96** cosine similarity (search threshold: 0.3).

### Negative Control

Unrelated phrase ("the weather is nice today") scored **<0.051** against all language variants.

## Conclusion

Cross-language search works correctly. A user searching in English will find semantically matching notes recorded in any of the 8 supported languages, and vice versa. No translation step is needed — the multilingual model handles this natively.

Verified: 2026-05-02
