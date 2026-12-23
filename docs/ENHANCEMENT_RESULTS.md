# Alter enhancement results

This report records Windows verification including the C01 browser source benchmark at `a5ff52c`, E05 staged verification with the UI fix at `6524a96`, P06 repair timings at `252359e`, and the P05 release baseline at `e5bfca9`. The earlier Windows checks through `1130e09` were measured on 22 December 2026.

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
| M05 · Long-session benchmark | Repeatable Windows Code runs at 32K and 64K with correctness, engine timing, token reuse and sampled memory measurements. | All four warm-start runs verified and matched their engine logs. The optimized run finished 3.24 s sooner at 32K and 50.49 s sooner at 64K. | [`ea401b8`](https://github.com/tuhinrawat/alter/commit/ea401b8) |
| M02 · Structured task state | A bounded record of earlier requests, edits, tests, and actions whose outcomes are unknown accompanies a resumed Code session. | All four warm-start runs verified. Resuming took 0.62 s less at 32K and 2.90 s more at 64K. | [`8c7838b`](https://github.com/tuhinrawat/alter/commit/8c7838b) |
| M03 · Code context compaction | Uses the recorded task state and short excerpts to make the handover for older turns. | Both warm-start 256K runs verified. Compaction took 7.87 s with M03 and 52.91 s with the earlier strategy. | [`9696517`](https://github.com/tuhinrawat/alter/commit/9696517), [`12fb133`](https://github.com/tuhinrawat/alter/commit/12fb133) |
| P03 · Code inference scheduling pilot | Gives the foreground Code session priority at the next local model-call boundary, with age-based promotion and cancellation. | All four 256K runs verified. Median time to first foreground output fell from 4.879 s to 0.505 s. | [`52d0d56`](https://github.com/tuhinrawat/alter/commit/52d0d56) |
| P04 · Code memory guard pilot | Holds queued background Code turns during RAM or VRAM pressure and releases them when memory recovers. | All four 256K runs verified under simulated pressure. With the guard enabled, foreground first output fell from 5.133 s to 0.507 s and the background turn resumed. | [`6d105af`](https://github.com/tuhinrawat/alter/commit/6d105af) |
| P05 · Release benchmark | Runs regression fixtures and optional live Code workloads, saves evidence, and compares matched passing runs across revisions. | All 18 fixture groups and all three live Code workloads passed on Windows at 256K. | [`e5bfca9`](https://github.com/tuhinrawat/alter/commit/e5bfca9) |
| P06 · Repair timings | Measures prefill, generation, tool execution, and local verification inside the repair turn. | The warm 256K repair passed and matched all 13 engine calls. Generation accounted for 82% of the non-compaction resume time. | [`252359e`](https://github.com/tuhinrawat/alter/commit/252359e) |
| P06 · Compact verification pilot | Shorter local reviewer verdicts, with full-format fallback and a checklist coverage retry. | Both formats passed 12/12 fixed-input trials and 2/2 full repairs at 256K on Windows. Median verification time in the full repairs fell from 10.453 s to 6.199 s. | [`bdca095`](https://github.com/tuhinrawat/alter/commit/bdca095) |
| P06 · Compact verification in Code UI | Three paired Windows Code tasks with the same starting projects and acceptance checks. | All six final runs passed. Verification was faster on all three tasks. Active request time improved on two tasks and increased on the failing-test fix. | [`b0ee15e`](https://github.com/tuhinrawat/alter/commit/b0ee15e) |
| E03 · Project Run & Test | Detects project commands, shows the command and working folder for approval, and reports the exit status and transcript in Code. | On Windows, the Python preset showed the expected failing test before repair and three passing tests after repair. A manual command confirmed the working folder after switching projects. | [`531460f`](https://github.com/tuhinrawat/alter/commit/531460f) |
| E04 · Managed project jobs | Tasks associates jobs with their projects, logs, preview ports and reported build outputs. Preview restores the selected running job after a browser refresh. | The Windows operator reported completing the two-preview UI checks. The local regression also verified isolated stop, port conflicts, and artifact reporting. | [`a3f337d`](https://github.com/tuhinrawat/alter/commit/a3f337d) |
| E05 · Staged verification | Code shows file checks, project test evidence and local request review in one card. | Windows confirmed a passing repair, a deliberate test failure and a denied run. The saved card became visible after the UI rendering fix. | [`7f70c89`](https://github.com/tuhinrawat/alter/commit/7f70c89), [`6524a96`](https://github.com/tuhinrawat/alter/commit/6524a96) |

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

## M05 long-session results on Windows

The `reorder-policy-v4` case used the same loaded model for all four warm-start runs. Baseline runs had M01 and P02 off. Optimized runs had both enabled. M04 was active in all runs. Each run fixed the policy, preserved the earlier audit value and the operator's latest route, recovered the exact old diagnostic, and reported the interrupted preview's outcome as unknown without retrying it. Engine log entries matched the completion requests in every run.

| Context | Variant | Verified | Elapsed | Prefill | New input tokens | Reused input tokens | Peak RAM | Peak VRAM |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 32K | Baseline | 1/1 | 126.66 s | 33.52 s | 82,362 | 38,266 | 41.93 GiB | 11.30 GiB |
| 32K | Optimized | 1/1 | 123.42 s | 30.51 s | 72,646 | 67,493 | 44.05 GiB | 10.94 GiB |
| 64K | Baseline | 1/1 | 113.43 s | 35.92 s | 86,803 | 233,482 | 44.00 GiB | 11.07 GiB |
| 64K | Optimized | 1/1 | 62.94 s | 20.69 s | 42,384 | 198,861 | 45.17 GiB | 10.57 GiB |

- **32K.** The run finished 3.24 s sooner, a 2.6% reduction. Prefill time fell 9.0% and new input tokens fell 11.8%. The share of input tokens reused rose from 31.7% to 48.2%. Sampled peak RAM rose 2.12 GiB and peak VRAM fell 0.36 GiB.
- **64K.** The run finished 50.49 s sooner, a 44.5% reduction. Prefill time fell 42.4% and new input tokens fell 51.2%. Total input across requests fell 24.7%, and the share reused rose from 72.9% to 82.4%. Sampled peak RAM rose 1.17 GiB and peak VRAM fell 0.50 GiB.

Each row represents one run, so the benchmark's displayed median is that run's elapsed time. The results measure M01 and P02 together on this workload. Repeated pairs with alternating run order would show how stable the time and memory differences are.

## M02 task state results on Windows

The `reorder-policy-task-state-v1` experiment isolates M02 with M01, P02, and M04 enabled in both variants. The benchmark verified the correct policy, exact prior diagnostic, checkpoint recovery, and handling of the interrupted preview in all four warm-start runs. The variant check also confirmed the expected task-state behavior during resume.

| Context | M02 | Verified | Elapsed | Prefill | New input tokens | Reused input tokens | Peak RAM | Peak VRAM | Resume | Resume tool steps |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 32K | Off | 1/1 | 86.50 s | 23.55 s | 74,663 | 79,793 | 42.47 GiB | 11.23 GiB | 19.09 s | 6 |
| 32K | On | 1/1 | 82.75 s | 23.36 s | 75,396 | 106,256 | 42.33 GiB | 11.15 GiB | 18.47 s | 7 |
| 64K | Off | 1/1 | 48.79 s | 17.42 s | 47,389 | 274,830 | 40.27 GiB | 11.16 GiB | 15.05 s | 5 |
| 64K | On | 1/1 | 54.26 s | 15.81 s | 43,759 | 247,202 | 41.36 GiB | 11.11 GiB | 17.95 s | 5 |

- **32K.** Resume time fell 0.62 s (3.2%) and the model took one additional tool step. Whole-run time fell 3.75 s (4.3%), with 733 more new input tokens.
- **64K.** Resume time rose 2.90 s (19.3%) with five tool steps in both runs. Whole-run time rose 5.47 s (11.2%), while prefill fell 1.61 s (9.2%) and new input fell by 3,630 tokens (7.7%).

Both variants completed the task correctly at both context sizes. This experiment confirms that the task-state record reached the local model. With one pair per context size and mixed timing results, a repeatable speed or correctness advantage remains unmeasured.

## M03 compaction results at 256K on Windows

The `reorder-policy-compaction-v2` case seeded the same 19 archive packets before the repair. Both runs started warm on the same model build at 262,144 tokens with M01, P02, M02, and M04 enabled. Both crossed the threshold of 183,500 estimated input tokens and used their intended strategy. Both preserved the operator's latest route and the original audit value, recovered the exact prior diagnostic, and treated the interrupted preview's outcome as unknown. The follow-up returned the correct route and audit value, and the engine log matched all 15 model requests in each run.

| Measure | Earlier compaction | M03 | Change |
| --- | ---: | ---: | ---: |
| Verified | 1/1 | 1/1 | Both passed |
| Total elapsed | 87.92 s | 51.22 s | 36.70 s less (41.7%) |
| Compaction | 52.91 s | 7.87 s | 45.04 s less (85.1%) |
| Resume, including compaction and repair | 72.94 s | 31.19 s | 41.75 s less (57.2%) |
| Follow-up | 2.00 s | 2.06 s | 0.06 s more |
| Estimated Code input before compaction | 195,593 | 196,515 | 922 more |
| Estimated Code input after compaction | 3,962 | 3,460 | 502 fewer (12.7%) |
| Estimated input to generate the summary | 144,356 | 2,749 | 141,607 fewer (98.1%) |
| Engine prefill | 48.63 s | 10.20 s | 38.43 s less (79.0%) |
| New input tokens across the run | 174,845 | 19,260 | 155,585 fewer (89.0%) |
| Reused input tokens across the run | 23,218 | 21,882 | 1,336 fewer |
| Sampled peak RAM | 48.40 GiB | 47.98 GiB | 0.42 GiB lower |
| Sampled peak VRAM | 11.52 GiB | 10.13 GiB | 1.39 GiB lower |

The main difference was the pause to condense older context. Both strategies left the repair with a much smaller prompt, and the follow-up took about two seconds in each run. This is one live pair on a seeded workload. The Windows results establish correctness for this case and an observed time reduction at 256K. Repeated live runs and live M03 results at smaller context sizes remain unmeasured.

## P03 Code inference scheduling results at 256K on Windows

The Windows `code_scheduling` fixture passed. The live pilot used two pairs at the 256K preset, running FIFO first in one pair and foreground priority first in the other. Both variants used one inference slot. Each run placed two short Code requests at the same occupied slot boundary and checked dispatch order and both answers.

| Measure | FIFO | Foreground priority | Change |
| --- | ---: | ---: | ---: |
| Verified | 2/2 | 2/2 | All passed |
| Median foreground first output | 4.879 s | 0.505 s | 4.374 s less (89.6%) |
| Median foreground queue | 3.791 s | 0.003 s | 3.788 s less |
| Median background queue | 0.039 s | 0.513 s | 0.474 s more |

Foreground output arrived sooner in the priority runs, and the background requests still completed. First output is measured at the Code host. This comparison measures two queued requests at a call boundary. The remaining wait for a model call already in progress, app rendering latency, and performance under sustained mixed workloads remain unmeasured.

## P04 Code memory guard results at 256K on Windows

The Windows `code_scheduling` and `metrics` fixtures passed. The live benchmark ran two pairs on the same loaded model with P03 priority on throughout. Each pair used real Code requests with a simulated high-to-low memory signal. Both variants verified the expected dispatch order and both answers. Peak RAM and VRAM came from live Strata readings.

| Measure | P03 priority | P03 priority with memory guard | Change |
| --- | ---: | ---: | ---: |
| Verified | 2/2 | 2/2 | All passed |
| Median foreground first output | 5.133 s | 0.507 s | 4.626 s less (90.1%) |
| Median foreground queue | 4.181 s | 0.000 s | 4.181 s less |
| Median background queue | 0.006 s | 0.641 s | 0.635 s more |
| Median background memory wait | 0.000 s | 0.640 s | 0.640 s more |
| Median sampled peak RAM | 46.686 GiB | 46.653 GiB | 0.033 GiB lower |
| Median sampled peak VRAM | 10.712 GiB | 10.802 GiB | 0.090 GiB higher |

The guard let the foreground request use the slot while the background request waited for simulated recovery. The small peak-memory differences were mixed. Latency and peak memory under naturally high RAM or VRAM usage remain unverified.

## P05 Windows release baseline at 256K

Suite `alter-release-v1` ran on Windows 11 with Python 3.14.0 at revision `e5bfca9`. All 18 fixture groups passed, covering 168 test cases. All three live Code workloads passed.

| Live workload | Result | Primary measure | Baseline | Peak RAM | Peak VRAM |
| --- | --- | --- | ---: | ---: | ---: |
| Compaction and repair | Passed | Resume time | 40.840 s | 46.718 GiB | 10.670 GiB |
| Code priority | Passed | Foreground first output | 0.497 s | — | — |
| Memory guard | Passed | Foreground first output | 0.505 s | 46.406 GiB | 10.993 GiB |

Memory guard ran with simulated pressure and live memory sampling. The Code priority case did not sample memory. Live project and PC file search, browser, Windows apps, research, design, and frontier-assisted workflows remain unverified. Use the saved `release.json` to compare a later revision on the same setup. [P05 Windows benchmark instructions](EVALUATION.md#p05-windows-release-benchmark)

## P06 repair timings at 256K on Windows

One warm optimized compaction run passed at 262,144 tokens. The task-state summary was used and all 13 engine requests matched. The repair issued five model calls and local verification issued two.

| Measure | Time |
| --- | ---: |
| Full resume | 39.420 s |
| Compaction | 8.000 s |
| Resume outside compaction | 31.420 s |
| Repair prefill | 3.197 s |
| Repair generation | 14.939 s |
| Repair tools | 0.033 s |
| Local verification, including the fixture check | 12.887 s |
| Verification prefill, included above | 1.974 s |
| Verification generation, included above | 10.837 s |

The model spent 25.776 s generating across the repair and verification calls, or 82% of the resume outside compaction. The four top-level repair measures account for 31.056 s of the 31.420 s outside compaction. This run identifies generation as the largest measured cost for this fixture. A speedup requires a paired experiment that preserves repair and verification quality. [P06 Windows benchmark instructions](EVALUATION.md#p06-repair-timings-at-256k-on-windows)

### Compact verification on Windows at 256K

The first three-pair pilot at 256K used commit `cbf6266`. The full format verified 9 of 12 cases and the compact format verified 11 of 12. Engine timing matched in all 24 trials. The compact format fell back to the full format twice.

The four unverified trials failed checklist coverage. Each returned the expected findings, including the correct repair with no findings. The follow-up benchmark at `bdca095` gave both formats one coverage retry and included it in the timing.

| Measure | Full | Compact | Change |
| --- | ---: | ---: | ---: |
| Verified trials | 12/12 | 12/12 | All passed |
| Engine timing matched | 12/12 | 12/12 | All matched |
| Full-format fallbacks | 0 | 3 | 3 more |
| Coverage retries | 4 | 1 | 3 fewer |
| Median verification wall time | 3.862 s | 1.972 s | 1.890 s less (48.9%) |
| Median generation time | 3.175 s | 1.274 s | 1.901 s less (59.9%) |
| Median generated tokens | 314.5 | 128.5 | 186 fewer (59.1%) |

Both formats accepted the correct repair and caught the changed route, missing audit value, and unsupported preview claim in all three pairs. The comparison used fixed requirements and completed repairs. Requirement extraction, total repair time, and the effect on broader Code workloads remain unmeasured by this pilot. [Compact verification instructions](EVALUATION.md#compact-local-verification-pilot)

### Compact verification in the full 256K repair benchmark

The Windows comparison used revision `3f13402` with two warm optimized compaction pairs. The first pair ran with compact verification off then on, and the second reversed the order. All four runs used task-state compaction, passed the repair and follow-up checks, and matched the engine log. Each run made two verification model calls.

| Pair | Compact verification | Verified | Matched engine calls | Resume | Compaction | Verification | Verification generation |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Off | Passed | 14 | 30.900 s | 7.770 s | 11.698 s | 10.175 s |
| 1 | On | Passed | 12 | 22.110 s | 6.430 s | 6.298 s | 4.481 s |
| 2 | On | Passed | 12 | 20.560 s | 5.130 s | 6.100 s | 4.470 s |
| 2 | Off | Passed | 13 | 33.530 s | 11.560 s | 9.208 s | 7.731 s |

Compact verification saved 5.400 s and 3.108 s across the two pairs. Median verification fell from 10.453 s to 6.199 s (40.7%), and median verification generation fell from 8.953 s to 4.476 s (50.0%). Median full resume fell from 32.215 s to 21.335 s (33.8%). Compaction was also shorter by a median of 3.885 s in these runs. After excluding compaction, median resume fell from 22.550 s to 15.555 s (31.0%). The two pairs establish an observed benefit for this workload. Broader Code workloads and the distribution of end-to-end gains remain unmeasured.

To reproduce the comparison, run the warm optimized 256K compaction benchmark with `ALTER_CODE_COMPACT_VERIFICATION=off` and `on`, reversing the order for the second pair. Use separate JSON output files and compare `repair_verification_s`, `repair_verification_generation_s`, `resume_s`, and `compaction_s` after checking `verified`, `engine_log_matched`, and `compact_verification` in each report. [256K benchmark instructions](EVALUATION.md#p06-repair-timings-at-256k-on-windows)

### Compact verification in the Windows Code UI at 256K

The Windows pilot ran A, B, and C with compact verification off, then C, B, and A with it on. The final runs passed all acceptance checks. A recorded the initial failing test and the three passing tests after editing `orders.py`. B changed two files and passed the protected-file check. C preserved the operator's route, set the audit tag, passed both tests, and reported that the preview never ran.

| Task | Verification off | Verification on | Active off | Active on | Active change | Tool steps off → on |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A · Failing test | 8 s | 6 s | 16.17 s | 25.64 s | +9.47 s | 4 → 7 |
| B · Two-file edit | 9 s | 5 s | 16.58 s | 14.02 s | −2.56 s | 5 → 6 |
| C · Resume after operator edit | 8 s | 5 s | 14.51 s | 11.33 s | −3.18 s | 4 → 3 |

Active time excludes approval wait. Analytics displays verification rounded to whole seconds. The median displayed verification saving was 3 s. A-on reported two requirement findings and added a correction round with log retrieval and another test run. Across the three tasks, active time totaled 47.26 s off and 50.99 s on. The interactive runs show a faster review stage and mixed end-to-end timing. The pilot remains opt-in. [UI test procedure](CODE_VERIFICATION_UI_TEST.md)

## E03 Run & Test on Windows

The Windows Code UI trial used disposable `A-off` and `B-off` fixtures on `531460f`.

| Check | Command | Observed result |
| --- | --- | --- |
| `A-off` before repair | `python -B -m unittest -v` | The result card showed `Exit 1`, the failure in `test_partial_case_rounds_up`, and the saved terminal transcript. |
| After switching to `B-off` | `Get-Location` | The Code card and command output both showed the `B-off` working folder. The card showed `Exit 0`. |
| `A-off` after repairing `orders.py` | `python -B -m unittest -v` | The Run & Test card showed `Exit 0`, all three tests passing, and the saved terminal transcript. |

The same Python preset showed both outcomes in the Code log. The working-folder check used the manual command option. [Windows reproduction steps](EVALUATION.md#e03-project-run--test-on-windows)

## E04 managed project jobs on Windows

The Windows operator reported completing the two-preview UI procedure on `a3f337d`. The procedure covers opening both project previews, restoring the selected preview after a browser refresh, and stopping one job while the other stays available.

The local `managed_jobs` fixture also ran two HTTP servers through Alter's approval and job APIs and checked their responses after stopping one server. It verified conflicting port claims, access to job logs after clearing the Terminal transcript, and artifact paths reported by a completed build. [Windows reproduction steps](EVALUATION.md#e04-two-project-previews-on-windows)

## E05 staged verification on Windows

The Windows trial used disposable `A-off` and `A-on` projects. The saved `A-off` run became visible after the Code UI was updated to `6524a96`.

| Check | Result shown in Alter |
| --- | --- |
| `A-off` repair | Python syntax passed. The initial test run returned `Exit 1` with `test_partial_case_rounds_up` failing. After the edit, the test suite returned `Exit 0` with all three tests passing. The local review details opened. |
| `A-on` deliberate defect | Python syntax passed. The test command after the edit returned `Exit 1`. The partial-case and whole-case tests failed, and the target-already-met test passed. |
| `A-off` approved Run & Test rerun | The project tests card showed `Exit 0` and three passing tests. |
| `A-off` denied Run & Test rerun | The project tests card showed **Not run**, displayed the denial reason, and left the exit code blank. |

The `A-on` request review initially treated the failed test result as a command that never executed. The follow-up at `b1fdfc3` passed local regression with an actual `Exit 1` and a simulated reviewer that misclassified the run. Windows verification covers the recorded test and approval outcomes. [Windows reproduction steps](EVALUATION.md#e05-staged-verification-on-windows)

## C01 browser source attribution on Windows

The `browser_sources` regression fixture passed. The live two-page benchmark ran on `a5ff52c` and returned `PASS` and `1/1 correct` in 35.7 seconds, with six steps, zero approval cards, and `verified=True`. Both pages used the title **Test desk**.

| Page | Verified value | Supporting text |
| --- | --- | --- |
| `/c01/north` | 12 units | `North Dock: Reorder floor: 12 units.` |
| `/c01/west` | 18 units | `West Dock: Reorder floor: 18 units.` |

The elevated PowerShell attempts ended before the browser handshake in both launch modes. The benchmark passed when rerun from standard PowerShell. In Alter, the comparison initially returned an answer without source rows because the running terminal host was older than the deployed UI. After the host restart, `/health` returned `browser_sources: true` and both panel checks passed.

| UI check | Elapsed | Result |
| --- | ---: | --- |
| Both pages readable | 13.7 s | **2 of 2 pages read.** Two source cards with the same title correctly attributed 12 units to North and 18 units to West, each with its URL and supporting quote. |
| West on a port outside Accounts | 7.9 s | **1 of 2 pages read.** North retained its 12-unit evidence. West showed **Unread**, the requested URL, and the reason access was refused. The overall task displayed **Not done**. |

The structured source cards rendered in both runs. The comparison summary in the first run displayed the generated Markdown table as plain text. [Windows reproduction steps](EVALUATION.md#c01-browser-source-attribution-on-windows)

After deploying `8609ce4` and refreshing Alter, the Windows operator confirmed that the comparison table rendered correctly. The partial-source rerun took 7.1 s and showed **Partial result · 1 of 2 pages read**. North's evidence still showed 12 units. The unread West card retained the requested URL and access refusal reason. Bold markers around the linked Read and Unread labels were still visible in the summary.

## Alter update verification on Windows

After deploying `eeaf59b` and refreshing the page, the header showed **Restart terminal host** while the previous host was running. The restarted host reported a new PID and a build identifier. The operator confirmed that the refreshed header then showed **Update verified**.

The local JavaScript checks also exercised the stale-tab and jointly stale states with simulated build identifiers. Those two states remain unverified in the live Windows UI. [Windows verification steps](EVALUATION.md#verify-an-alter-update-on-windows)

## Project file search and sidebar labels on Windows

After deploying `c91bdfd` and restarting the terminal host, the Windows operator confirmed that **Files → Search project** found file contents and that the sidebar displayed labels alongside its icons. The local fixtures covered same-name files in different folders, filename search, and matching line numbers. The simulated page check also covered opening the matched line and clearing search results on a project switch. [Windows verification steps](EVALUATION.md#verify-files-search-and-sidebar-labels-on-windows)

## Reproduce the checks

From an Alter checkout with the baseline Git object available, run:

```powershell
python .\research\evaluate_local.py --only project_search --only session_recovery --only terminal_results --only tool_observations --only prompt_prefix --only context_budget --only metrics --only long_session_benchmark --only code_scheduling
python -I -B .\shell-tool\desktop\tests\test_tool_observations.py --compare
python -I -B .\shell-tool\desktop\tests\test_context_budget.py --compare
```

For a live P02 rerun, use fresh copies of the same test project, the same model, context preset, warm-up and approval settings. Keep `ALTER_TOOL_OBSERVATIONS=on`, toggle `ALTER_CODE_PROMPT_PREFIX` between `off` and `on`, and restart the host between settings. In Analytics, record median and p90 step waits, reused and new input tokens, active time and test results. Alternate the order across pairs to check for warm-up or run-order effects. [Evaluation guide](EVALUATION.md)

For M05, use the same model build and the same benchmark revision for both variants at each context size. [M05 Windows benchmark instructions](EVALUATION.md#m05-long-session-benchmark-on-windows)

For M02, select `--experiment task-state` for all four runs and compare resume time and tool steps after checking verification. [M02 Windows benchmark instructions](EVALUATION.md#m02-task-state-benchmark-on-windows)

For M03, select `--experiment compaction` and use `--context 256k` for the primary comparison. Check verification and then compare the summary input, compaction time, resume time, and follow-up time. [M03 Windows benchmark instructions](EVALUATION.md#m03-compaction-benchmark-on-windows)

For P03, use `--context 256k --pairs 2` and check that both answers and dispatch order verify before comparing the queue and first-output timings. [P03 Windows benchmark instructions](EVALUATION.md#p03-code-inference-scheduling-on-windows)

For P04, add `--memory-test` and compare foreground first output and background memory wait with both variants verified. [P04 Windows benchmark instructions](EVALUATION.md#p04-code-memory-backpressure-on-windows)
