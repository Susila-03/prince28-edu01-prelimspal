# Notes

## D11 · Chunking: two strategies

<!-- chunks:start -->
| | fixed | structure |
|---|---|---|
| Documents | 45 | 45 |
| Chunks | 650 | 711 |
| Parents (bigger context) | 0 | 222 |
| Tokens in all chunks | 240,103 | 234,380 |
| Smallest | 22 | 22 |
| 10% are below | 375 | 217 |
| Median | 398 | 352 |
| 90% are below | 400 | 397 |
| Largest | 400 | 400 |
| Tiny (under 20 tokens) | 0 | 0 |
| Over the limit | 0 | 0 |
| Exact duplicates | 0 | 0 |
| Document with most chunks | Sub_Division_IMD_2017 (52%) | PCA (45%) |
| of kind `table` | 0 | 323 |
| of kind `text` | 650 | 388 |

Chunk limit: 400 tokens. Histogram (tokens: chunks):

```
fixed
       0-49 ##                             40
      50-99                                0
    100-199                                2
    200-299                                2
    300-399 ############################## 505
    400-599 ######                         101
    600-999                                0
      1000+                                0
structure
       0-49 ##                             41
      50-99                                3
    100-199                                7
    200-299 ####                           66
    300-399 ############################## 540
    400-599 ###                            54
    600-999                                0
      1000+                                0
```
<!-- chunks:end -->
