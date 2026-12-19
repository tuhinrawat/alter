# Frontier A/B evaluation (hard set)

Generated 2026-12-19 20:17. 6 tasks; hidden tests the agent never saw.

| Condition | Tasks fully solved | Hidden tests passed | Avg time | Avg steps | Frontier cost | Cost per solved task |
|---|---|---|---|---|---|---|
| local | 4/4 | 26/26 | 110 s | 24.0 | $0.000 | $0.000 |
| checks | 6/6 | 40/40 | 225 s | 44.2 | $0.375 | $0.063 |
| plan | 4/4 | 26/26 | 126 s | 13.8 | $0.153 | $0.038 |

## Per task

| Task | local | checks | plan |
|---|---|---|---|
| bank | 6/6 ✓ | 6/6 ✓ · $0.115 | 6/6 ✓ · $0.059 |
| cron | 8/8 ✓ | 8/8 ✓ · $0.134 | 8/8 ✓ · $0.095 |
| expr | 6/6 ✓ | 6/6 ✓ · $0.045 | 6/6 ✓ |
| justify | 6/6 ✓ | 6/6 ✓ · $0.011 | 6/6 ✓ |
| semver | - | 7/7 ✓ · $0.040 | - |
| toposort | - | 7/7 ✓ · $0.030 | - |

## What the frontier checks found

- **bank** (checks, final check, pass): Outgoing statement lines were changed from format_amount(-cents) to format_amount(cents). The request says negative amou; split rejects an src that is not in balances only via a KeyError from self.balances[src]. It also does not reject src ap; transfer with src == dst is accepted. The code subtracts then adds, so the balance is unchanged but a history entry is r; The tests do not cover split when src is unknown, split with an empty dsts, an invalid split amount leaving state unchan
- **cron** (checks, final check, fixing): Restriction is detected by the field text != '*', so '*/2' in DOM or DOW counts as restricted. Classic cron treats a fie; Seeding `day` with after.hour and after.minute is fine for the first day. But the first-day branch with day_matches fals; int() accepts forms like ' 5', '+5', '1_0' and '٣'. '+5' and '1_0' are junk, not valid cron numbers. A range like '5--' ; No test for '*/2' in DOM or DOW, for the 5-year boundary, for a step on a single number ('5/10'), for empty list items (
- **expr** (checks, final check, decide): `0 ** -1` raises ZeroDivisionError (0**-1 in Python) rather than ValueError. Also `0.0 ** -1`. Huge powers like `9**9**9; Division by zero is checked with `right == 0`, but float underflow or overflow can still raise OverflowError (e.g. `10**; `c.isdigit()` accepts Unicode digits such as '²' or '٣'. `int('²')` raises a plain ValueError with an unhelpful message,; No tests for `0 ** -1`, `.` alone, `1.2.3`, `()`, `2 ** `, an unmatched `)`, or `1 / (2-2)`.
- **justify** (checks, final check, pass): The visible test_extra_spaced_evenly_left_first case does not exercise remainder distribution. The test_extra_to_left_ga; There is no test where a long word is split mid-text and the pieces are packed with neighbouring words. There is also no
- **semver** (checks, final check, pass): str.isdigit() accepts Unicode digits (e.g. '²', Arabic-Indic '١'). int('²') raises ValueError by accident, but '١.0.0' p; Pre-release identifiers are not character-validated. '1.0.0-al$pha', '1.0.0-a b' and '1.0.0-' + '_' are accepted, althou; A '-' inside build metadata is handled correctly, but a version like '1.0.0+' or '1.0.0-+x' is rejected only by the empt; Tests do not cover sort_versions with pre-releases, nor consistency between sort key and compare. Also no test for non-s
- **toposort** (checks, final check, pass): CycleError requires a positional `cycle` argument. The request only says it subclasses ValueError with a `cycle` attribu; A cycle where nodes are stuck only because they are downstream of a cycle is handled by the walk. However, `min(d for d ; Tie-breaking is tested only on a tiny case. The test for a chain with mixed readiness, where a later-unlocked node is sm
