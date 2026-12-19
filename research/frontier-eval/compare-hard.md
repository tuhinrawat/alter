# Hard eval: before and after the challenging judge, compact messages and learning loop

| Condition | Solved (before → after) | Hidden tests | Avg time | Frontier calls | Frontier cost | Avg tokens per call (in / out) |
|---|---|---|---|---|---|---|
| local | 4/6 → **6/6** | 38/40 → 40/40 | 87 s → 115 s | 0 → 0 | $0.000 → **$0.000** | - → - |
| checks | 6/6 → **6/6** | 40/40 → 40/40 | 125 s → 225 s | 12 → 16 | $0.609 → **$0.375** | 6565 / 1329 → 5506 / 985 |
| plan | 5/6 → **6/6** | 39/40 → 40/40 | 159 s → 201 s | 17 → 17 | $1.130 → **$0.640** | 6493 / 2444 → 4334 / 2475 |

## Per call type (after)

| Condition | Call | Calls | Avg in | Avg out | Avg cost |
|---|---|---|---|---|---|
| checks | final check | 6 | 5057 | 894 | $0.0191 |
| checks | re-check | 6 | 3675 | 661 | $0.0140 |
| checks | rescue | 4 | 8927 | 1607 | $0.0442 |
| plan | final check | 6 | 6995 | 853 | $0.0261 |
| plan | plan | 6 | 2126 | 5772 | $0.0704 |
| plan | re-check | 5 | 3792 | 467 | $0.0123 |

## Per task

| Task | local before | local after | checks before | checks after | plan before | plan after |
|---|---|---|---|---|---|---|
| bank | 5/6 | 6/6 ✓ | 6/6 ✓ · $0.119 | 6/6 ✓ · $0.115 | 6/6 ✓ · $0.381 | 6/6 ✓ · $0.109 |
| cron | 8/8 ✓ | 8/8 ✓ | 8/8 ✓ · $0.110 | 8/8 ✓ · $0.134 | 8/8 ✓ · $0.197 | 8/8 ✓ · $0.121 |
| expr | 6/6 ✓ | 6/6 ✓ | 6/6 ✓ · $0.057 | 6/6 ✓ · $0.045 | 6/6 ✓ · $0.240 | 6/6 ✓ · $0.100 |
| justify | 6/6 ✓ | 6/6 ✓ | 6/6 ✓ · $0.158 | 6/6 ✓ · $0.011 | 6/6 ✓ · $0.103 | 6/6 ✓ · $0.115 |
| semver | 6/7 | 7/7 ✓ | 7/7 ✓ · $0.052 | 7/7 ✓ · $0.040 | 6/7 · $0.125 | 7/7 ✓ · $0.106 |
| toposort | 7/7 ✓ | 7/7 ✓ | 7/7 ✓ · $0.113 | 7/7 ✓ · $0.030 | 7/7 ✓ · $0.084 | 7/7 ✓ · $0.089 |
