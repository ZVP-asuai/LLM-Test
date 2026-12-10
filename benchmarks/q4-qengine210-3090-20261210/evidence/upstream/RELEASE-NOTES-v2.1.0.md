# QEngine 2.1.0 (v2.1.0)

- html_url: https://github.com/bpx03/QEngine/releases/tag/v2.1.0
- tag_name: v2.1.0
- published_at: 2026-12-09T13:19:25Z
- created_at: 2026-12-09T12:16:47Z
- target: main
- release id: 475219861
- prerelease: false, draft: false

_source: GitHub API `repos/bpx03/QEngine/releases`, fetched 2026-12-10; body below is verbatim._

---

# QEngine 2.1.0

**Main feature: dynamic conversation slots.** You set only the most conversations at once; a slot uses memory only while its conversation is active, so a high max no longer costs speed or context. Details and numbers below.

**Who gets faster** (my measurements against 2.0.0, details below)
- Qwen3.8-Flash-Next on 2 cards: one conversation +4.7 % / +7.1 % (narrative / code), 4 / 8 at once +27 % / +22 %.
- Qwen3.8-27B on 3 cards with several conversations: 4 at once +11 %, and a bigger KV pool (1,374,208 vs 1,229,824 tokens).
- Qwen3.8-27B on one 24 GB card: DFlash2 is now the default, one conversation +22 % (code 273.9 vs 223.5 tok/s), and 166,912 tokens of context.
- Inkling-2-Mini on one card with several conversations: up to 8 at once instead of 2, 4 / 8 at once +27 % / +51 %.
- Qwen4-35B-A3B on 8-16 GB cards: 57,344 instead of 40,960 tokens of context on 8 GB (Linux), faster decode when experts live in host RAM (8 GB with `FLASH_KV=ram`: 86.4 vs 76.4 tok/s; 16 GB with `FLASH_KV=ram`: 9-11 %), and no more slowdown after the first image (#86).
- Windows machines with 2 cards without GPU P2P: the first long prompt no longer hangs (#93).
- No change: Qwen4-35B-A3B on 24 GB cards or 2 cards (within ±2.5 %), and on Windows the lazy slot memory stays off (8 GB context as in 2.0).

**Dynamic conversation slots.** You now set only the most conversations that may run at once (`FLASH_MAX_SEQS`, `QE_MAX_SEQS`, `INK_SLOTS`, or "Max conversations at once" in the Windows panel); the engine does the rest. It starts with one active slot and gives a new conversation another slot only when it needs one: when every other conversation is busy, when an idle one is likely to come back soon (an agent between tool calls), or when there is memory to spare. Otherwise the new conversation takes over the slot of an idle one, which moves to the host-RAM archive and is restored from there on its next turn. An idle conversation is never lost for this: when its copy would not fit in the archive (or the archive is off), it keeps its slot and the new conversation gets a fresh one. Beyond the max, requests wait in the queue as before. A slot that holds no conversation gives its memory back to the model, so a high max no longer costs speed or context. Measured on my machine (RTX 3090, Linux, December 8-9, 2026), against 2.0:

| model | setup | 2.0 | 2.1 |
|---|---|---:|---:|
| Qwen4-35B-A3B | one 16 GB card (RTX 3090 with its memory limited), 16 conversations one after the other: expert-cache slots left on the card / decode afterwards | 9,618 slots | 11,327 slots, decode about 3 % faster |
| Qwen4-35B-A3B | the same with the KV cache in host RAM (`FLASH_KV=ram`) | 10,650 slots | 15,040 slots, decode 9-11 % faster |
| Qwen4-35B-A3B | one 8 GB card with `FLASH_KV=ram`, one conversation | 76.4 tok/s | 86.4-86.6 tok/s |
| Qwen4-35B-A3B | one 8 GB card (Linux): context at start | 40,960 tokens; max 16 conversations did not start | 57,344 tokens, also at max 16 |
| Qwen4-35B-A3B | one 12 GB card, 16 slots: the first request after the start | 135.2 tok/s | 149.0 tok/s |
| Qwen3.8-Flash-Next | 2 cards, 4 / 8 conversations at once (aggregate) | 300.5 / 401.5 tok/s | 381.9 / 489.6 tok/s |
| Qwen3.8-27B | KV pool at the default max of 16, 3 / 2 cards | 1,229,824 / 623,616 tokens | 1,374,208 / 815,104 tokens |
| Qwen3.8-27B | one card: context per conversation at the default max of 16 | 57,344 tokens | 204,800 tokens (see below for the drafter) |
| Qwen3.8-27B | 3 cards, 4 conversations at once (aggregate) | 622 tok/s | 690.7 tok/s |
| Inkling-2-Mini | one card: conversations at once / context per conversation | 2 / 125,920 tokens (62,432 at 8 fixed slots) | 8 / 122,848 tokens |
| Inkling-2-Mini | one card, 4 / 8 conversations at once (aggregate) | 214.5 / 214.4 tok/s (2 slots) | 275.1 / 328.0 tok/s |

Greedy output is unchanged on every model (same md5 as 2.0.0 on all reference runs). Off-switches: `FLASH_DYN_SLOTS=0` (Qwen4 / Flash-Next), `QE_SLOT_LAZY=0` (27B), `INK_DYN_SLOTS=0` (Inkling). Details: [Conversations at once](https://github.com/bpx03/QEngine#conversations-at-once-dynamic-slots) and [Serving behaviour](https://github.com/bpx03/QEngine/blob/main/docs/api.md#serving-behaviour).

**Qwen3.8-27B on one card uses the DFlash2 drafter by default.** Without `--max-ctx`, a single card now loads the DFlash2 drafter and serves the largest context that fits next to it (166,912 tokens on a 24 GB card). One conversation: code 273.9 vs 223.5 tok/s with MTP drafts (the 2.0 default, measured with `--max-ctx 131072` on the 2.1 code the same day; +22.6 %), narrative 133.7 vs 110.1 (+21.4 %); 4 conversations at once 361.3 vs 354.2 tok/s. `--max-ctx 204800` gives the whole 204,800 tokens with MTP drafts, and the log says how to get DFlash2 back.

**Fixes**
- Two cards without GPU P2P (for example most 2-card Windows machines, or cards with fewer than 79 SMs such as an RTX 5060 Ti): the first prompt longer than 32 tokens could hang until the watchdog ended the server (exit code 75). The prefill all-reduce kernels wait at a barrier for all their thread blocks, and on a 36-SM card built with a newer CUDA not all of them fit on the card at once. The engine now launches at most the card's SM count minus a fifth, and prints one line per card when it caps. The 2.0 workaround `QE_AR_RS_ROWS=0` is no longer needed (#93).
- Qwen4-35B-A3B on a 16 GB card: decode stayed about 13 % lower after the first image (or any other new conversation) of a boot. The cause was not the image: each new conversation claimed slot memory from the expert cache and gave it back only after 30 s idle. An idle conversation now gives it back within seconds while another one decodes (#86).
- Every engine now prints a backtrace on a fatal signal (before: only Flash-Next / Qwen4); `FLASH_FATAL_BT=0` turns it off (#83).
- `FLASH_PROF_PF` waits for every card before it starts and stops the profiler, so a capture holds the whole prefill pass (#79).
- `FLASH_XBYTES` says that it counts prefill traffic only (#80); corrected code comments that gave Flash-Next sizes in the Qwen4 build (#81).
- `FLASH_KV=ram`: the start-up line shows the smallest card's free VRAM and the fit's own per-card estimate instead of fixed numbers (#89).
- The ready line reads `ready, context N, max seats S, kv ram|vram` (#90).
- More CPU unit tests run in `ctest` (20 instead of 12), and the public export now carries every test file (#92).
- Tool calls: when a model writes a typed tool parameter as a Python literal (`True` / `False` / `None` / `[True, False]` / `{'a': 1}`), the server now returns the declared JSON type (boolean, null, array, object) instead of the string "True". JSON is still tried first, and parameters declared as string are never changed. A BFCL measurement on Qwen4-35B-A3B with such a fix went from 71 % to 81 % (#100).
- A client that sends back an assistant turn with the tool-call argument keys in another order now reuses the cached reply instead of prefilling it again. The diag log tells `REPLY_REORDERED` apart from `REPLY_CHANGED`; `QE_TURN_KEY_CANON=0` turns it off (#101).

**Changes against 2.0.0 for the models already released** (same machine, December 8 and 9, 2026; tok/s; one session each)

| model / setup | point | 2.0.0 | 2.1.0 | change |
|---|---|---:|---:|---:|
| Qwen4-35B-A3B A-KF, 2 cards | one conversation, narrative / code | 395.8 / 578.7 | 393.7 / 588.1 | -0.5 % / +1.6 % |
| Qwen4-35B-A3B A-KF, 1 card | one conversation, narrative / code | 292.7 / 450.8 | 292.2 / 449.9 | -0.2 % / -0.2 % |
| Qwen4-35B-A3B A-KF, 2 cards | 4 / 8 / 16 conversations (aggregate) | 866 / 1,299 / 1,662 | 877.9 / 1,296.5 / 1,657.9 | +1.4 % / -0.2 % / -0.2 % |
| Qwen4-35B-A3B A-KF, 1 card | 4 / 8 conversations | 631 / 859 | 646.8 / 875.1 | +2.5 % / +1.9 % |
| Qwen3.8-Flash-Next, 3 cards | one conversation, narrative / code | 315.4 / 474.3 | 319.1 / 460.4 | +1.2 % / -2.9 % |
| Qwen3.8-Flash-Next, 3 cards | 8 conversations | 887.8 | 895.2 | +0.8 % |
| Qwen3.8-Flash-Next, 2 cards | one conversation, narrative / code; 10K prompt (prefill tok/s) | 215.8 / 246.2; 4,962 | 226.0 / 263.7; 5,027 | +4.7 % / +7.1 %; +1.3 % |
| Qwen3.8-Flash-Next, 2 cards | 4 / 8 conversations | 300.5 / 401.5 | 381.9 / 489.6 | +27 % / +22 % |
| Qwen3.8-27B, 3 cards | one conversation, narrative / code | 281.9 / 508.2 | 274.8 / 519.8 | -2.5 % / +2.3 % |
| Qwen3.8-27B, 3 cards | prefill 10K / 90K (tok/s) | 6,279 / 5,004 | 6,291 / 5,126 | +0.2 % / +2.4 % |
| Qwen3.8-27B, 3 cards | 1 / 4 / 8 / 16 conversations (aggregate) | 313 / 622 / 861 / 1,002 | 369.1 / 690.7 / 854.1 / 1,007 | +18 % / +11 % / -0.8 % / +0.5 % |
| Qwen3.8-27B, 1 card | one conversation, code / narrative (new default DFlash2; 2.0 default MTP drafts, measured on the 2.1 code with `QE_DRAFTER=mtp`) | 223.5 / 110.1 | 273.9 / 133.7 | +22.6 % / +21.4 % |
| Inkling-2-Mini, 1 card | one conversation, narrative / code (1.6.0 numbers: the Inkling engine did not change in 2.0) | 162 / 223 | 160.9 / 215.6 | -0.7 % / -3.3 % |
| Inkling-2-Mini, 1 card | prefill 10K / 90K (tok/s) | 6,186 / 4,945 | 6,908 / 5,241 | +11.7 % / +6.0 % |

Single sessions; the club-3090 code run has a wide run spread (Flash-Next 3 cards: 440-479 tok/s in this run). The 2.0.0 numbers for Flash-Next, 27B 3 cards and the concurrency rows come from the full suite that ran on the 2.0.0 engine code the same week; DeepSeek-V4.1-Flash, GLM-5.3-Flash and gpt-oss-120B changed only in the crash handler (#83).

**Known limits**
- Lazy slot memory (a slot takes graphics memory only while it is used) is Linux only. On Windows every slot's memory is set aside when the model loads, as in 2.0: Qwen4-35B-A3B on an 8 GB card keeps the 2.0 context (40,960 tokens at 4 conversations; Linux 57,344), and Qwen3.8-27B keeps its 2.0 slot memory. The rest of dynamic slots works on Windows too.
- Inkling-2-Mini on one card at the default max of 8 conversations: 122,848 tokens per conversation, a little below 2.0's one-card default of 2 fixed slots (125,920). With all 8 slots in use at once the shared pool holds 57,344 tokens (2.0 at 8 fixed slots: 62,464). `INK_DYN_SLOTS=0` gives 2.0's fixed slots back. On two cards Inkling keeps 2.0's fixed slots.
- Windows: the installer is not code-signed. Windows SmartScreen may say "Windows protected your PC": click **More info**, then **Run anyway**. Check the download against `QEngine-2.1.0-win-x64.sha256` (`Get-FileHash` in PowerShell).

**Release tests** (2.1.0 build, 3× RTX 3090 with GPU P2P, Linux, stock clocks; December 9, 2026). 2.0.0 references: the 2.0.0 release gates (December 8) and, for points they did not rerun, the full suite on the 2.0.0 engine code the same day. Speeds in tok/s (decode, or aggregate decode for several conversations), single sessions.

*Build and unit tests*

| test | result |
|---|---|
| Build, all 7 engines | 0 new compiler warnings vs 2.0.0 (606 warning lines, the same set; DeepSeek-V4.1-Flash 104, gpt-oss-120B 21, Inkling-2-Mini 34, as in 2.0.0) |
| Unit tests (`ctest`) | 20 of 20 pass (2.0.0: 12 of 12) |
| CPU server tests of the public export | all pass: scheduler, thinking budget, tool_choice, tool-call parsing, reasoning effort, gpt-oss C API (0 failed), gpt-oss server (0 failed), parser chunking (5 of 5 parts, 0 failed: its stand-in for a request object lacked a field added before 2.0.0 and stopped with an error; the test is fixed, the server code is unchanged) |
| Tool-call fixes (#100, #101), unit tests | Python-literal tool arguments: 63 of 63; turn key with reordered argument keys: 24 of 24; server CPU tests 10 of 10 |
| Public export | builds from the export tree; unit tests there 20 of 20; server starts on the mock engine; every new source and test file is in the export |

*Same output (greedy md5 = stored references)*

| test | result |
|---|---|
| Qwen4-35B-A3B engine | 5 of 5: 1 card MTP code / narrative, 1 card DFlash2, 2 cards, D3 at a 10K prompt |
| Qwen3.8-Flash-Next engine | 4 of 4: 3 and 2 cards, short and 10K prompts |
| Qwen3.8-27B engine | 1 of 1 (r27); one conversation without drafts 128.0 tok/s (2.0.0: 127.5) |
| Inkling-2-Mini engine | 5 of 5: teacher-forced, the same with every slot's memory taken from the pool, speculative 9 of 9 items = plain greedy (also with the pool layout), 8 conversations batched = alone 8 of 8 |
| Qwen4-35B-A3B A-KF on one 8 / 12 / 16 GB card (RTX 3090 with its memory limited) | 9 of 9 (code, narrative, 8K prompt on each card size); 8 GB code / narrative 93.2 / 78.5 tok/s (2.0.0: 93.0 / 78.4) |
| Through the server, 8 prompts × 200 tokens, 1 and 8 at once | 5 of 5 equal to the references, 1 at once = 8 at once in all 5: Qwen3.8-27B on 1 / 2 / 3 cards, Inkling-2-Mini on 1 / 2 cards |

*Server starts ('17*23' -> '391', 0 error lines)*

| test | result |
|---|---|
| Every model at its defaults | 8 of 8: Qwen4 A-KF 2 cards (27 s) and 1 card (21 s), Flash-Next 3 cards (33 s), 27B 3 cards (24 s), DeepSeek-V4.1-Flash (42 s), GLM-5.3-Flash (61 s), gpt-oss-120B (18 s), Inkling-2-Mini 1 card (12 s; checked with a 400-token limit, as it always reasons first: '391', 47 tokens) |
| Qwen4 A-KF on one 8 / 12 / 16 GB card | 3 of 3 (16 / 14 / 14 s); 8 GB context 57,344 tokens |
| Every server of the dynamic-slot, stress and issue tests | all answered; 0 error lines except the deliberate #93 control below |

*One conversation (club-3090 bench, 5 runs, thinking off; narrative / code, tok/s)*

| setup | 2.0.0 | 2.1.0 | change |
|---|---:|---:|---:|
| Qwen4-35B-A3B A-KF, 2 cards | 395.8 / 578.7 | 393.7 / 588.1 | -0.5 % / +1.6 % |
| Qwen4-35B-A3B A-KF, 1 card | 292.7 / 450.8 | 292.2 / 449.9 | -0.2 % / -0.2 % |
| Qwen3.8-Flash-Next, 3 cards | 315.4 / 474.3 | 319.1 / 460.4 (code runs 440-479) | +1.2 % / -2.9 % |
| Qwen3.8-Flash-Next, 2 cards | 215.8 / 246.2 | 226.0 / 263.7 | +4.7 % / +7.1 % |
| Qwen3.8-27B, 3 cards | 281.9 / 508.2 | 274.8 / 519.8 | -2.5 % / +2.3 % |
| Qwen3.8-27B, 1 card (2.0: MTP drafts; 2.1 default: DFlash2; 3 × 512 greedy tokens, code / narrative) | 223.5 / 110.1 | 273.9 / 133.7 | +22.6 % / +21.4 % |
| Inkling-2-Mini, 1 card (vs 1.6.0: its engine did not change in 2.0) | 162 / 223 | 160.9 / 215.6 | -0.7 % / -3.3 % |

*Prefill (tok/s)*

| setup | 2.0.0 | 2.1.0 |
|---|---:|---:|
| Qwen3.8-Flash-Next, 2 cards, 10K prompt | 4,962 | 5,027 (+1.3 %) |
| Qwen3.8-27B, 3 cards, 10K / 90K | 6,279 / 5,004 | 6,291 / 5,126 (+0.2 % / +2.4 %) |
| Inkling-2-Mini, 1 card, 10K / 90K (vs 1.6.0) | 6,186 / 4,945 | 6,908 / 5,241 (+11.7 % / +6.0 %) |

*Several conversations (club-3090 concurrency probe, 256-token prompts and replies, aggregate tok/s; all probes clean)*

| setup | 2.0.0 | 2.1.0 |
|---|---:|---:|
| Qwen4-35B-A3B A-KF, 2 cards, 4 / 8 / 16 at once | 866 / 1,299 / 1,662 | 877.9 / 1,296.5 / 1,657.9 (+1.4 % / -0.2 % / -0.2 %) |
| Qwen4-35B-A3B A-KF, 1 card, 4 / 8 | 631 / 859 | 646.8 / 875.1 (+2.5 % / +1.9 %) |
| Qwen3.8-Flash-Next, 3 cards, 8 | 887.8 | 895.2 (+0.8 %) |
| Qwen3.8-Flash-Next, 2 cards, 4 / 8 | 300.5 / 401.5 | 381.9 / 489.6 (+27 % / +22 %) |
| Qwen3.8-27B, 3 cards, 1 / 4 / 8 / 16 | 313 / 622 / 861 / 1,002 | 369.1 / 690.7 / 854.1 / 1,007 (+18 % / +11 % / -0.8 % / +0.5 %) |
| Qwen3.8-27B, 1 card, 4 (2.0: MTP; 2.1: DFlash2) | 354.2 | 361.3 (+2.0 %) |
| Inkling-2-Mini, 1 card, 1 / 4 / 8 (2.0: 2 fixed slots) | 148.9 / 214.5 / 214.4 | 150.1 / 272.2 / 324.6 |

*Quality: club-3090 8-pack (150 tasks per leg, one sampled run; pass@1 (pass@3), thinking off / on)*

| model / setup | 2.1.0 | reference | change | note |
|---|---|---|---|---|
| Qwen4-35B-A3B A-KF, 2 cards | 112 (124) / 120 (133) | 115 (126) / 124 (135), the 2.0.0 engine code | -3 / -4 | one sampled run; greedy output (md5) identical to 2.0.0 |
| Qwen3.8-Flash-Next, 3 cards | 124 (131) / 131 (138) | 123 (132) / 126 (133), the 2.0.0 engine code | +1 / +5 | one sampled run; greedy output identical |
| Qwen3.8-27B, 3 cards | 110 (123) / 128 (137) | 114 / 128 (1.5.0, the last 27B run) | -4 / 0 | one sampled run; greedy output identical |
| Inkling-2-Mini, 1 card, dynamic slots (max 8) | 124 (134) / 119 (130) | 122 / 124 (1.6.0, on 2 cards) | +2 / -5 | one sampled run; greedy output identical; the reference ran on a different card count |

Every 8-pack server: 0 error lines, 0 graph out-of-memory; 0 empty replies for Qwen4, Flash-Next and Inkling; 27B: one tool call that did not parse twice, recovered by the server's second retry (1 tool call returned).

*Long prompts, stress and memory pressure*

| test | result |
|---|---|
| Qwen4 A-KF 2 cards: a 248,610-token needle while 3 conversations decode | found; first token 50.3 s (2.0.0: 50.3 s); 15 of 15 decode requests × 1,500 tokens, 0 errors, longest pause 0.34 s (0.38 s) |
| Qwen4 A-KF 2 cards, `--max-ctx 1M`: a 1,040,380-token needle while 1 conversation decodes | found; first token 269.3 s (268.9 s); 29 of 29 requests, 0 errors, longest pause 1.74 s (1.93 s) |
| Flash-Next 3 cards: a 199,680-token needle while 2 conversations decode | found; first token 51.0 s (51.9 s); 8 of 8 requests, 0 errors, longest pause 0.40 s (0.40 s) |
| Qwen4 A-KF 2 cards: 8 conversations for 15 min mixing tool_choice, JSON schema / object, logprobs and stop sequences | 2,353 requests, 0 HTTP errors, 0 error lines, 0 loop stops, 0 empty replies; the checker flagged 2 of 2,353: two JSON-object answers (long lists of steps) reached the test client's 700-token limit and ended with finish reason "length" (1.7.4 had 3 such cuts) |
| Started while another process holds 6 GB per card | Qwen4 A-KF 2 cards: serves (plain TP2, KV pool 476,160 / 478,208 tokens, as 2.0.0), chat before and after the memory is freed; Qwen3.8-27B 3 cards: serves (KV pool 799,744 tokens), chat before and after; 0 error lines |
| Inkling-2-Mini 1 card, started while another process holds 6 GB | stops at load with a plain message ("the weights + drafter need ~20.2 GB, the smallest context ~0.6 GB more"), no crash: its one-card weights don't fit in the 18 GB left. With 2 GB held: serves (pool 57,344 tokens), answers before and after the memory is freed, 0 error lines |
| Graphics memory taken by another process while new conversations start (4, then 3 rounds, then 4 requests) | Qwen4 on one 8 GB card (the other process got 864 MB) 20 of 20, Qwen3.8-27B one card (4,256 MB) 32 of 32, Inkling-2-Mini one card (912 MB) 32 of 32 answered; 0 error lines |
| Qwen3.8-27B one card: 8 parallel chats, then one long prompt | 150,038 and 160,038 tokens: 2 of 2 answered with the needle |

*Small cards (one RTX 3090 with its memory limited)*

| test | result |
|---|---|
| Qwen4 A-KF greedy output on 8 / 12 / 16 GB | 9 of 9 = references (see above) |
| Server start on 8 / 12 / 16 GB | 3 of 3 '391' |
| 8 GB: context at start, 4 / 16 conversations | 57,344 / 57,344 tokens (2.0.0: 40,960 / did not start) |

*Dynamic slots and the issues fixed*

| test | result |
|---|---|
| Issue #86 protocol, 16 GB card (warm-up, 5 replies, an image, 3 × 5 replies, 512 greedy tokens each) | expert-cache slots after 16 conversations 11,327 (2.0: 9,618); decode medians 229.9 / 240.5 / 241.3 / 240.6 tok/s, after-image / before 1.046 against 0.997 between the last two blocks (pass: not below the drift); KV cache in RAM: 15,040 slots (2.0: 10,650), 1.053 against 0.992; 26 slot reuses, 0 lost |
| Agent pattern (3 agents, 8 turns each, 5 s tool pauses), 16 GB card | 0 lost; turn median / 90th percentile 0.607 / 0.877 s (2.0 with the #86 fix: 0.588 / 0.835 s); small-VRAM mode 0.513 / 0.776 s (0.505 / 0.706 s) |
| Conversations kept (4 chats, 6 one-shot requests, the chats' second turns), archive off / 0.25 GB | Qwen4 16 GB 4 of 4 / 4 of 4 (KV cache in RAM, 0.25 GB: 4 of 4); Qwen3.8-27B one card 0 of 4 / 0 of 4 (2.0: the same); Inkling-2-Mini one card 0 of 4 / 3 of 4 (2.0: 0 of 4 / 0 of 4); no conversation lost that 2.0 keeps |
| Issue #100: the reported tool request on Qwen4 A-KF, one card, real server | `include_human_impact` came back as the string "True" on the 2.1.0 engine build with the old server; with the fix, as the boolean `true`; the other arguments are equal |
| Issue #101: assistant turn sent back verbatim, then with its tool-call argument keys swapped (Qwen4 A-KF, one card, real server) | swapped keys: 1,147 of 1,164 prompt tokens cached (before the fix 1,090, the reply was prefilled again) = the verbatim turn's 1,147 |
| Issue #93: two cards without peer access, one limited to 36 of its SMs, the all-reduce code built with CUDA 13.5 (1 block of 512 threads per SM, the condition of the report), first prompt 155 / 338 tokens | 3 of 3 answered in 0.2-0.3 s (one while another conversation decoded 600 tokens), '391' after each; control with the 2.0.0 launch size: no answer, the watchdog stops it after 20.3 s (the reported hang). With the release compiler (CUDA 13.1): answered in 0.2 s |

*Windows and Docker*

| test | result |
|---|---|
| Windows package, built by this release's workflow (https://github.com/bpx03/QEngine/actions/runs/48299946412) | built for RTX 30 / 40 / 50 (sm_86 / 89 / 120): engine DLLs, package, installer; smoke test on a Windows runner without a GPU 68 of 68 checks (engine DLL load skipped there: no driver); SHA-256 of the setup.exe and zip verified 2 of 2 |
| Windows panel | panel tests 159 of 159; browser checks (Chromium + Firefox) 60 of 60 |
| Docker images, built and pushed by this release's workflow (https://github.com/bpx03/QEngine/actions/runs/48299946404) | both images in 19.8 min with the new compiler cache (88 of 90 compiler-cache hits; 2.0.0 without the cache: 36.8 min); smoke test of both images (version 2.1.0, build id, 7 engine libraries load, server help, torch import) passed before the push |

```bash
docker pull ghcr.io/bpx03/qengine:latest   # = 2.1.0, text only
docker pull ghcr.io/bpx03/qengine:vision   # = 2.1.0-vision, with the image encoder
```


