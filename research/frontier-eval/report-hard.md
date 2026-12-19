# Frontier A/B evaluation (hard set)

Generated 2026-12-19 20:41. 6 tasks; hidden tests the agent never saw.

| Condition | Tasks fully solved | Hidden tests passed | Avg time | Avg steps | Frontier cost | Cost per solved task |
|---|---|---|---|---|---|---|
| local | 6/6 | 40/40 | 115 s | 24.0 | $0.000 | $0.000 |
| checks | 6/6 | 40/40 | 225 s | 44.2 | $0.375 | $0.063 |
| plan | 6/6 | 40/40 | 201 s | 21.7 | $0.640 | $0.107 |

## Per task

| Task | local | checks | plan |
|---|---|---|---|
| bank | 6/6 ✓ | 6/6 ✓ · $0.115 | 6/6 ✓ · $0.109 |
| cron | 8/8 ✓ | 8/8 ✓ · $0.134 | 8/8 ✓ · $0.121 |
| expr | 6/6 ✓ | 6/6 ✓ · $0.045 | 6/6 ✓ · $0.100 |
| justify | 6/6 ✓ | 6/6 ✓ · $0.011 | 6/6 ✓ · $0.115 |
| semver | 7/7 ✓ | 7/7 ✓ · $0.040 | 7/7 ✓ · $0.106 |
| toposort | 7/7 ✓ | 7/7 ✓ · $0.030 | 7/7 ✓ · $0.089 |

## What the frontier checks found

- **bank** (checks, final check, pass): Outgoing statement lines were changed from format_amount(-cents) to format_amount(cents). The request says negative amou; split rejects an src that is not in balances only via a KeyError from self.balances[src]. It also does not reject src ap; transfer with src == dst is accepted. The code subtracts then adds, so the balance is unchanged but a history entry is r; The tests do not cover split when src is unknown, split with an empty dsts, an invalid split amount leaving state unchan
- **cron** (checks, final check, fixing): Restriction is detected by the field text != '*', so '*/2' in DOM or DOW counts as restricted. Classic cron treats a fie; Seeding `day` with after.hour and after.minute is fine for the first day. But the first-day branch with day_matches fals; int() accepts forms like ' 5', '+5', '1_0' and '٣'. '+5' and '1_0' are junk, not valid cron numbers. A range like '5--' ; No test for '*/2' in DOM or DOW, for the 5-year boundary, for a step on a single number ('5/10'), for empty list items (
- **expr** (checks, final check, decide): `0 ** -1` raises ZeroDivisionError (0**-1 in Python) rather than ValueError. Also `0.0 ** -1`. Huge powers like `9**9**9; Division by zero is checked with `right == 0`, but float underflow or overflow can still raise OverflowError (e.g. `10**; `c.isdigit()` accepts Unicode digits such as '²' or '٣'. `int('²')` raises a plain ValueError with an unhelpful message,; No tests for `0 ** -1`, `.` alone, `1.2.3`, `()`, `2 ** `, an unmatched `)`, or `1 / (2-2)`.
- **justify** (checks, final check, pass): The visible test_extra_spaced_evenly_left_first case does not exercise remainder distribution. The test_extra_to_left_ga; There is no test where a long word is split mid-text and the pieces are packed with neighbouring words. There is also no
- **semver** (checks, final check, pass): str.isdigit() accepts Unicode digits (e.g. '²', Arabic-Indic '١'). int('²') raises ValueError by accident, but '١.0.0' p; Pre-release identifiers are not character-validated. '1.0.0-al$pha', '1.0.0-a b' and '1.0.0-' + '_' are accepted, althou; A '-' inside build metadata is handled correctly, but a version like '1.0.0+' or '1.0.0-+x' is rejected only by the empt; Tests do not cover sort_versions with pre-releases, nor consistency between sort key and compare. Also no test for non-s
- **toposort** (checks, final check, pass): CycleError requires a positional `cycle` argument. The request only says it subclasses ValueError with a `cycle` attribu; A cycle where nodes are stuck only because they are downstream of a cycle is handled by the walk. However, `min(d for d ; Tie-breaking is tested only on a tiny case. The test for a chain with mixed readiness, where a later-unlocked node is sm
- **bank** (plan, final check, pass): Zero or negative int cents are accepted: _to_cents returns ints unchecked. transfer(a,b,-100) passes the funds check and; Zero is accepted ('0', '0.00') despite the request that amounts be positive. It also accepts forms like '1e2', ' 1 ', '+; Zero-cent shares are allowed. When amount < number of accounts, some destinations get 0 and zero-amount history entries ; History is recorded as one (src, None, cents) entry plus (None, d, share) entries instead of transfer-style (src, d, amt
- **cron** (plan, final check, pass): dow '*/n' uses range 0-7, so '*/7' yields {0} and '*/2' yields 0,2,4,6 (same as 0-6) but '*/3' yields 0,3,6 plus 7->0; s; The test for `*/3` in the day-of-week field expects Jan 3, 2026 (Saturday). By the Qwen summary, `*/3` over 0-6 is {0,3,
- **expr** (plan, final check, decide): Huge exponents or results can raise uncaught errors: `10.0 ** 400` and `2.5 ** 10000` raise OverflowError, and `2 ** 100; `ch.isdigit()` accepts Unicode digits such as '²' or Arabic-Indic digits. `int('²')` raises a bare ValueError, and '²' i; A lone '.' reaches `float('.')`: j is start+1 after the dot, so the `j == start` guard never fires. The result is the ba; Deep nesting such as '(' * 2000 raises RecursionError, which is not a ValueError.
- **semver** (plan, final check, pass): Regexes use `$` with `.match`, which allows a trailing newline. '1.0.0\n', '1.0.0-alpha\n' and '1.0.0+a\n' are accepted ; No test covers trailing newline or other whitespace in versions.
- **toposort** (plan, final check, pass): No test pins exact cycle membership when acyclic nodes depend on a cycle and a separate unrelated cycle also exists. Two
