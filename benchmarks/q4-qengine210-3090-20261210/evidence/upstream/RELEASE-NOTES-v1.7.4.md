# QEngine 1.7.4 (v1.7.4)

- html_url: https://github.com/bpx03/QEngine/releases/tag/v1.7.4
- tag_name: v1.7.4
- published_at: 2026-12-07T01:57:20Z
- created_at: 2026-12-07T01:57:11Z
- target: main
- release id: 471715899
- prerelease: false, draft: false

_source: GitHub API `repos/bpx03/QEngine/releases`, fetched 2026-12-10; body below is verbatim._

---

# QEngine 1.7.4

**Much faster with several conversations at once (Qwen4-35B-A3B, Qwen3.8-Flash-Next).** When a reply reaches its thinking budget, the closing tokens now go through the normal batched decode step instead of taking that reply out of the batch. Measured with thinking on (club-3090 concurrency probe, greedy, 256-token prompts and replies), total tok/s:

| setup | conversations at once | 1.7.3, tok/s total | 1.7.4, tok/s total |
|---|---:|---:|---:|
| Qwen4 A-KF, 2 cards | 4 | 766 | **875** |
| Qwen4 A-KF, 2 cards | 8 | 1,039 | **1,295** |
| Qwen4 A-KF, 2 cards | 16 | 1,237 | **1,681** |
| Qwen4 A-KF, 1 card | 4 | 568 | **651** |
| Qwen4 A-KF, 1 card | 8 | 713 | **872** |
| Flash-Next, 3 cards | 8 | 744 | **882** |

**Tools, structured output, logprobs and stop sequences no longer slow everyone else down (Qwen4, Flash-Next).** Until now, one reply with `tool_choice` required / named, `response_format` (JSON schema), `logprobs` or stop sequences stepped alone or switched off launch-ahead for the whole batch. These replies now decode inside the batched step. On Qwen4 with 2 cards, the three other conversations next to one such reply:

| reply beside them | other conversations, 1.7.3 → 1.7.4 (tok/s each) | that reply itself |
|---|---:|---:|
| `tool_choice: required` | 138 → 231 | 175 → 258 |
| `response_format` JSON schema | 152 → 228 | 185 → 246 |
| `logprobs` (top 5) | 121-128 → 229-231 | 85 → 230 |
| stop sequences | 230-235 → 236-242 | 229 → 236 |

A single `logprobs` request alone: 137 → 346 tok/s. Four plain conversations run at 234-241 tok/s each, so the special reply now costs the others almost nothing. Tool calls stay well-formed and JSON output is unchanged; a greedy `logprobs` reply now depends on what else is in the batch, like any other reply (`FLASH_LP_BATCH=0` gives the old path).

**Conversations keep their pace while a long prompt prefills (Qwen4, 2 cards, D3).** One conversation decoding next to a 68K-token prompt: 119 → 178 tok/s; two conversations: 237 → 272 tok/s together. The long prompt's first token comes up to 0.25 s later (of about 5 s), because the decoding conversations now really use their share of the cards.

**Fixes**
- With several conversations at once, undoing tokens after a stop sequence could process an undone token a second time and change the following text (Qwen4, Flash-Next). Fixed.
- First-token times no longer double in later rounds of a busy server: one slow host-memory registration paused pinning of the conversation archive for 30 s, making every archive write about ten times slower. Pinning now pauses only under real host-memory pressure (Qwen4, Flash-Next, 27B).
- `--replicas`: each replica took the full default KV archive and pinned-prefix budgets although the start-up plan printed half (#72). The defaults are now split across replicas as printed; an explicit `FLASH_KV_ARCHIVE_GB` / `FLASH_PREFIX_GB` applies to each replica as given.
- With the on-demand vision encoder, text decode stayed 8-20 % slower after images on cards with little free memory, because part of the experts lent to the encoder never came back (#71). They now all return, and the first image of a boot is as fast as later ones (0.46 → 0.30 s to the first token).
- Qwen4 on smaller cards: when D3 can't fit, that is now decided before the KV pool is sized, so its memory goes to the pool (or to experts) at start instead of staying idle.
- Qwen4 effort levels: `reasoning_effort: "off"` turns thinking off, and `/api/stats` shows the template's real default (`high`). With a per-effort thinking-budget map, Qwen4 requests at `medium` and requests that name no effort now use the `high` entry.
- `tool_choice` required + `logprobs` + a thinking budget no longer fails at the forced close of `<think>`.
- With P2P, `FLASH_PFB_BIG=4096` or lower (the 1.7.2 workaround) no longer stops the start.
- Engine log lines on shared code paths no longer name another model; the model is named once at start.

**Release tests** (the 1.7.4 release build on 3× RTX 3090, GPU P2P, server defaults unless noted)

Same output: greedy tokens are identical to the stored references on Qwen4-35B-A3B (1 card, 1 card with DFlash2, 2 cards, D3 at 10K), Qwen3.8-Flash-Next (TP3, TP2) and Qwen3.8-27B. No checkpoint changed in this release, so next-token KL against BF16 is the same as in the [model tables](https://github.com/bpx03/QEngine/blob/main/docs/models/qwen4-35b-a3b.md).

Every model starts and answers (Qwen4 A-KF / A-INT6 / A, Flash-Next, 27B, DeepSeek-V4.1-Flash, GLM-5.3-Flash, gpt-oss-120B, Inkling-2-Mini), with no error lines.

Quality, club-3090 8-pack: 150 tasks in 8 packs, run once with thinking off and once with it on; pass@1 = solved at the first try, pass@3 = within three tries:

| model | thinking off, pass@1 (pass@3) | thinking on, pass@1 (pass@3) | earlier |
|---|---:|---:|---|
| Qwen4-35B-A3B A-KF, 2 cards | 113 (129) | 126 (135) | first Qwen4 8-pack |
| Qwen3.8-Flash-Next, 3 cards | 126 (135) | 125 (137) | 1.5.0: 120 off, 125 on |

Per pack, tasks passed with thinking off · on (out of the number in the header):

| model | toolcall (15) | instructfollow (15) | structoutput (15) | dataextract (15) | reasonmath (15) | bugfind (15) | hermesagent (20) | cli (40) |
|---|---|---|---|---|---|---|---|---|
| Qwen4 A-KF | 14 · 13 | 7 · 14 | 14 · 14 | 13 · 13 | 13 · 14 | 10 · 13 | 13 · 13 | 29 · 32 |
| Flash-Next | 12 · 14 | 12 · 14 | 13 · 14 | 12 · 12 | 15 · 13 | 15 · 14 | 13 · 15 | 34 · 29 |

One conversation (club-3090 benchmark, tok/s), level with 1.7.3 within its run spread:

| model | narrative, 1.7.3 | narrative, 1.7.4 | code, 1.7.3 | code, 1.7.4 |
|---|---:|---:|---:|---:|
| Qwen4 A-KF, 2 cards | 391 | 398 | 628 | 598 |
| Qwen4 A-KF, 1 card | 293 | 295 | 452 | 449 |
| Qwen4 A-INT6, 2 cards | 368 | 374 | 563 | 550 |
| Qwen4 A, 2 cards | 395 | 405 | 611 | 590 |
| Flash-Next, 3 cards | 312 (1.7.1) | 311 | 458 (1.7.1) | 469 |

Code runs on 1.7.3 spread widely (Qwen4 A-KF 2 cards: 573 to 702 tok/s across runs), so the code differences are within that spread.

Stress and long context:

| test | result |
|---|---|
| Qwen4 A-KF, 2 cards: a 249K-token needle while 3 conversations decode | found; first token 50.2 s; decoders 15 × 1,500 tokens, 0 errors, longest pause 0.33 s |
| Qwen4 A-KF, 2 cards, `--max-ctx 1M`: a 1,040K-token needle while 1 conversation decodes | found; first token 269 s; longest decode pause 1.82 s |
| Qwen4 A-KF, 2 cards, started with 6 GB per card taken by another process | serves (plain TP2, all experts on the cards), chat before and after the memory is freed |
| Qwen4 A-KF, 2 cards: 8 conversations for 15 min mixing `tool_choice` required / named, JSON schema, JSON object, logprobs, stop sequences and their combinations, streamed and not | 2,352 requests, 0 HTTP errors; one greedy thinking loop ended by the loop guard |
| Flash-Next, 3 cards: a 200K-token needle while 2 conversations decode | found; first token 51.4 s; longest decode pause 0.41 s |
| Flash-Next, 3 cards: the same 8-conversation mix for 5 min | 549 requests, 0 HTTP errors |

New switches: `QE_FORCED_CLOSE_BATCH`, `FLASH_FORCE_BATCH`, `FLASH_CUT_AFTER`, `QE_TOOL_THINK_BAN`, `FLASH_CON_BATCH`, `FLASH_LP_BATCH`, `FLASH_STOP_AHEAD`, `FLASH_D3_AHEAD`, `QE_EFFORT_BY_MODEL`, `QE_SAMPLING_THINKING` / `QE_SAMPLING_NON_THINKING`, `FLASH_CP_HOST` (D3 without P2P, experimental), debug `FLASH_NF_SITES` and `FLASH_LP_CHECK`. Details: [docs/advanced.md](https://github.com/bpx03/QEngine/blob/main/docs/advanced.md).

```bash
docker pull ghcr.io/bpx03/qengine:latest   # = 1.7.4, text only
docker pull ghcr.io/bpx03/qengine:vision   # = 1.7.4-vision, with the image encoder
```

