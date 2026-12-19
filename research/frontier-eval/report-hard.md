# Frontier A/B evaluation (hard set)

Generated 2026-12-19 19:08. 6 tasks; hidden tests the agent never saw.

| Condition | Tasks fully solved | Hidden tests passed | Avg time | Avg steps | Frontier cost | Cost per solved task |
|---|---|---|---|---|---|---|
| local | 4/6 | 38/40 | 87 s | 16.5 | $0.000 | $0.000 |
| checks | 6/6 | 40/40 | 134 s | 24.2 | $0.606 | $0.101 |
| plan | 5/6 | 39/40 | 159 s | 20.7 | $1.130 | $0.226 |

## Per task

| Task | local | checks | plan |
|---|---|---|---|
| bank | 5/6 | 6/6 ✓ · $0.119 | 6/6 ✓ · $0.381 |
| cron | 8/8 ✓ | 8/8 ✓ · $0.110 | 8/8 ✓ · $0.197 |
| expr | 6/6 ✓ | 6/6 ✓ · $0.057 | 6/6 ✓ · $0.240 |
| justify | 6/6 ✓ | 6/6 ✓ · $0.158 | 6/6 ✓ · $0.103 |
| semver | 6/7 | 7/7 ✓ · $0.049 | 6/7 · $0.125 |
| toposort | 7/7 ✓ | 7/7 ✓ · $0.113 | 7/7 ✓ · $0.084 |

## What the frontier checks found

- **bank** (checks, final check, pass): The regex `^(\d+)(?:\.(\d{1,2}))?$` accepts "0", "0.0" and "0.00", so parse_amount returns 0 instead of raising. The doc; _cents accepts the int 0, so transfer(a, b, 0) succeeds and records a zero-amount history entry. It also accepts bool Tr; When amount < len(dsts) (e.g. 0.01 across 3 accounts), split calls transfer with a share of 0. Today that produces zero-; No test checks that zero amounts ("0", "0.00", or int 0 in transfer/split) are rejected. Also untested: a split whose am
- **cron** (checks, final check, pass): test_dom_or_dow_when_both_restricted only checks a date where the day-of-week side matches first (Monday Jan 5). An impl; test_seconds_and_microseconds_are_zeroed passes after=datetime(2026,1,1,10,0,0). Its comment claims 10:00:30.123, but th
- **semver** (checks, final check, pass): Build metadata is never validated: '1.0.0+' and '1.0.0+a..b' are accepted, although empty identifiers must raise ValueEr; No tests for empty build metadata, a trailing '-', or non-ASCII digits.; Cannot see the full file. The listed tests appear to cover empty build metadata, trailing '-', non-ASCII digits, and inv
- **toposort** (checks, final check, pass): test_cycle_raises says it checks that 'every step really is a dependency', but it only checks that the path is closed, h
- **bank** (plan, final check, decide): `open()` only treats the exact strings "0" and "0.00" as a zero opening balance. Other valid spellings of zero such as "; `open()` changed how integer opening balances are read. The old code ran them through `parse_amount` (float), so `open("; `all(c in "0." for c in t)` is vacuously True for an empty string. So `open("x", "")`, `open("x", "   ")`, `open("x", ".; Previous issue #2 is still open. Before this change, `open("a", 5)` gave 500 cents (5.00); now it gives 5 cents, a silen
- **expr** (plan, final check, pass): `value ** rhs` with a negative base and a non-integer exponent returns a complex number in Python 3. For example, `evalu; The spec says an all-integer expression without `/` should return an int when the result is whole. Integer bases with ne; No tests cover negative-base fractional powers or the whole-result type rule for negative integer exponents, so the two 
- **toposort** (plan, final check, pass): test_long_chain_no_recursion_limit and test_long_chain_with_cycle call sys.setrecursionlimit(100) and never restore it. ; test_long_chain_with_cycle only checks that the cycle is closed (first == last). It does not check that each element dep
