# Alter enhancement results

Measured on Windows on 22 December 2026. This report covers the project navigation, recovery, terminal, and Code context changes through `1130e09`.

## Release summary

| Enhancement | What shipped | What was verified | Commit |
| --- | --- | --- | --- |
| Project search | Persistent local symbol index for Code map and symbol lookup. Candidate definitions are validated against the current source before reuse. | The Windows `project_search` regression suite passed. The suite covers definition lookup and refresh after edits. | [`0d7decc`](https://github.com/tuhinrawat/alter/commit/0d7decc) |
| Session recovery | Ordered, atomic session snapshots. Interrupted tool calls whose outcomes are unknown are recorded as interrupted and require reconciliation before retry. | The Windows `session_recovery` regression suite passed. | [`0d7decc`](https://github.com/tuhinrawat/alter/commit/0d7decc) |
| Analytics and regression runner | Request, approval, queue, tool and verification timings, plus a repeatable local fixture runner. | Analytics regressions passed locally. Both Windows P02 requests displayed their settings, timings, engine estimates and test outcome. | [`0d7decc`](https://github.com/tuhinrawat/alter/commit/0d7decc) |
| E02 · Terminal results | Exit status, compiler and test diagnostics with output line ranges, and full transcript downloads for retained runs. | The Windows `terminal_results` suite passed. Its PowerShell fixture verified exit code 7 and recovered a multiline compiler diagnostic buried in a long log. | [`b3ae5a7`](https://github.com/tuhinrawat/alter/commit/b3ae5a7) |
| M01 · Bounded tool output | Shorter model-facing file and terminal observations, with revision-checked source reads and exact transcript line retrieval. | The Windows fixture comparison passed. A live Code session reused the revision from a broad file read to retrieve and quote exactly line 120. | [`dc0d549`](https://github.com/tuhinrawat/alter/commit/dc0d549) |
| P02 · Stable prompt prefixes | Changing Git state travels with conversation updates. Analytics measures the wait from tool completion to the next model output. | The Windows pilot met its median wait target in one paired run. Both request cards reported passing tests. | [`34af6e2`](https://github.com/tuhinrawat/alter/commit/34af6e2) |
| M04 · Full-request context budget | Code estimates the complete request, reserves reply space, and shows estimated and engine-reported input side by side when available. Analytics can also show sampled memory peaks. | All seven Windows comparison checks passed. A live Code session displayed the full budget for a short prompt and again after a text attachment. | [`1926d15`](https://github.com/tuhinrawat/alter/commit/1926d15) |

The Windows `sync.ps1` deployment helper was also used to pull both checkouts, refresh the UI patch and restart the running host before the live comparison. [Deployment commits](https://github.com/tuhinrawat/alter/compare/dc0d549...0093605) The M04 deployment follow-up added verification for both checkouts, the restarted host and served browser assets. The live screenshots confirm the full meter was running. [Deployment follow-up](https://github.com/tuhinrawat/alter/commit/1130e09)

## M01 fixture comparison

The Windows comparison used `b3ae5a7` as the baseline. It replayed the same repeated file reads, batch read, successful command, failed command and exact follow-up evidence reads.

| Measure | E02 baseline | M01 | Change |
| --- | ---: | ---: | ---: |
| Characters added to model-facing tool history | 85,719 | 18,513 | 78.4% fewer |
| Evidence checks passed | 4/4 | 4/4 | Same |

Both revisions recovered the exact source table row and original lines from successful and failed commands. Both preserved the original compiler diagnostic and exit status. These measurements describe fixture text size. Token counts and inference latency for M01 alone were unmeasured.

## P02 live Windows comparison

The two Code requests used the same three-fix Git exercise, with M01 enabled throughout. P02 off ran at 17:09 and P02 on at 17:14 local time. Both request cards showed passing tests and zero approval wait. Figures come from the displayed Analytics values.

| Measure | P02 off | P02 on | Change |
| --- | ---: | ---: | ---: |
| Median wait between Code steps | 0.64 s | 0.49 s | 23.4% lower |
| p90 wait between Code steps | 1.43 s | 0.61 s | 57.3% lower |
| Measured step waits | 9 | 10 | +1 |
| Sum of displayed step waits | 7.68 s | 5.24 s | 2.44 s lower |
| Request time excluding approval wait | 35.00 s | 26.10 s | 8.90 s lower |
| New input tokens | 19,904 | 10,779 | 45.8% fewer |
| Reused input tokens | 65,400 | 82,955 | 17,555 more |
| Share of input tokens reused | 76.7% | 88.5% | +11.8 percentage points |
| Model calls | 12 | 13 | +1 |
| Tool steps | 10 | 11 | +1 |
| Final tests | Passed | Passed | Same |

The observed median improvement exceeded the 20% pilot target. The typical pause was 0.15 s shorter. The full request also had shorter generation and verification times, and the two runs took different tool paths. The 8.90 s request difference therefore includes effects beyond prompt reuse. The p90 is sensitive to individual pauses at 9 and 10 samples. This pair supports the pilot result on this task. Broader performance claims require additional matched runs.

## M04 context budget on Windows

### Fixture comparison

The Windows suite passed `context_budget`, `prompt_prefix`, and `metrics`. All seven comparison checks passed against `34af6e2` using a 32,768-token context window. The baseline meter counted conversation history. M04 estimates the prepared request, including system instructions, tool definitions, conversation text, and images, then reserves space for a reply.

| Fixture | Baseline history estimate | M04 input estimate | M04 reply reserve | Free after reserve | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| Short prompt | 26 | 7,124 | 8,192 | 17,452 | Fits |
| Text and image attachments | 9,471 | 17,417 | 8,192 | 7,159 | Fits |
| Long session | 16,552 | 23,654 | 8,192 | 922 | Fits with little room |
| Oversized request | 20,052 | 27,154 | 8,192 | 0 | Flagged before dispatch |

The baseline sent a fixed 16,384-token reply limit. Adding that limit to the new full-request estimate for the long fixture would exceed a 32,768-token window. The separate regression test verifies that an oversized request reaches the guard before any model call and keeps the current attachment available.

### Live text-attachment check

The user sent `Reply only with M04_OK.` twice in the same Windows Code session with a reported window of 262,144 tokens. The second turn included the text fixture and the preceding exchange. Qwen returned `M04_OK` both times.

| Meter field | Short prompt | Text attachment turn | Change |
| --- | ---: | ---: | ---: |
| Conversation and text files | 43 | 8,693 | +8,650 |
| Estimated input | 7,749 | 16,399 | +8,650 |
| Engine-reported input | 6,525 | 13,564 | +7,039 |
| Reply reserve | 16,384 | 16,384 | Same |
| Free after reserve | 238,011 | 229,361 | −8,650 |

The estimate ran 18.8% high on the first turn and 20.9% high on the second. Free space fell as the request grew, and the reply reserve held. These two turns verify the live meter and text-attachment behavior. Image cost and over-budget rejection were covered by fixtures. Live memory peaks and a general estimate accuracy rate remain unmeasured.

## Reproduce the checks

From an Alter checkout with the baseline Git object available, run:

```powershell
python .\research\evaluate_local.py --only project_search --only session_recovery --only terminal_results --only tool_observations --only prompt_prefix --only context_budget --only metrics
python -I -B .\shell-tool\desktop\tests\test_tool_observations.py --compare
python -I -B .\shell-tool\desktop\tests\test_context_budget.py --compare
```

For a live P02 rerun, use fresh copies of the same test project, the same model, context preset, warm-up and approval settings. Keep `ALTER_TOOL_OBSERVATIONS=on`, toggle `ALTER_CODE_PROMPT_PREFIX` between `off` and `on`, and restart the host between settings. In Analytics, record median and p90 step waits, reused and new input tokens, active time and test results. Alternate the order across pairs to check for warm-up or run-order effects. [Evaluation guide](EVALUATION.md)

## Next validation milestone

M05 adds repeatable long-session Code benchmarks to compare verified completion, exact evidence recovery, prompt processing, new and reused input tokens, and sampled memory. Establish matched 32K and 64K baselines where the model supports them before evaluating structured task state and compaction in M02 and M03.
