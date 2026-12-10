# QEngine 2.0.0 (v2.0.0)

- html_url: https://github.com/bpx03/QEngine/releases/tag/v2.0.0
- tag_name: v2.0.0
- published_at: 2026-12-08T19:28:00Z
- created_at: 2026-12-08T19:27:02Z
- target: main
- release id: 474227301
- prerelease: false, draft: false

_source: GitHub API `repos/bpx03/QEngine/releases`, fetched 2026-12-10; body below is verbatim._

---

# QEngine 2.0.0

**QEngine on Windows.** I now ship a Windows installer: `QEngine-2.0.0-win-x64-setup.exe` (below, with its `.sha256`). It runs Qwen4-35B-A3B, Qwen3.8-Flash-Next and Qwen3.8-27B. The other models stay Linux only for now. Only the NVIDIA driver is needed: the CUDA runtime and Python come with it, there is no admin prompt, and it installs for your user. The installer checks your graphics card and says plainly when it is not supported. It asks where to keep models and how many conversations you want at once, then puts a **QEngine** icon on the desktop. The icon opens a local panel in your browser:

- **Chat**: a simple chat with your models. It starts the server and loads the model by itself. It has a thinking menu with the levels the model supports (Qwen4: off / low / high / xhigh). Each reply gets a line with tokens in / out, speed and time to the first token.
- **Models**: one-click downloads with pause / resume. Every model is listed; the ones your computer can't run are greyed out with the reason (too little VRAM or RAM, unsupported card, old driver, disk space). One model is recommended for your hardware, with the speed I measured for that setup. Models already on disk are found under their Hugging Face or `--local-dir` names.
- **Server** and **Monitor**: start / stop, the real status (Stopped / Starting / Loading / Ready / Error), logs, and the server's live dashboard.
- **This computer**: driver, cards, RAM, disk and GPU scheduling, each problem with a "how to fix" link.
- **Connect other apps**: the OpenAI-compatible address (`http://127.0.0.1:9292/v1`), the model names and examples.
- **Settings**: models folder, port, max conversations at once, update checks, start with Windows.
- **Updates**: a notice when a newer QEngine (or a newer revision of a downloaded model) is out. The download is checked against its SHA-256 before the installer runs. Nothing about your computer is sent, and the check can be turned off.

Details: [docs/windows.md](https://github.com/bpx03/QEngine/blob/main/docs/windows.md).

**Qwen4-35B-A3B on one 8, 12 or 16 GB card (small-VRAM mode).** On one card below 18 GiB the engine now switches to a small-VRAM mode by itself; no flag is needed (`FLASH_SMALL_VRAM=0` turns it off). Routed experts that don't fit stay in host RAM, the hot ones are cached on the card, and the context and slots are fitted to the card. If a load still runs out of memory, it loads again in the same process with a smaller fit instead of failing. 1.7.4 refused an 8 GB card and cut the context to 24,576 tokens on 12 GB. Measured on an RTX 3090 with its memory limited to the card size (real cards of these sizes have less memory bandwidth), checkpoint A-KF, one conversation:

| card | 1.7.4 | 2.0.0: context | decode, narrative / code (tok/s) | server, short reply (tok/s) |
|---|---|---:|---:|---:|
| 8 GB | does not start | 40,960 | 78.5 / 93.3 | 75 |
| 12 GB | 86.8 tok/s narrative, context 24,576 | 262,144 | 136.1 / 153.1 | 145 |
| 16 GB | 180.8 tok/s narrative | 262,144 | 240.0 / 256.8 | 207 |

Greedy output on these cards is identical to a full 24 GB card.

**Faster defaults.** Three changes found while porting to Windows are now on by default on Linux too. All three give the same greedy output as before, except the Flash-Next 2-card prefill split (KL below).

| change | before (1.7.4 default) | now |
|---|---:|---:|
| Qwen4-35B-A3B, 2 cards, decode at 500K context (sparse-attention indexer tile scores + segmented selection) | 310.5 tok/s | 345.0 tok/s (+11 %) |
| the same at 1M context | 232.6 tok/s | 274.7 tok/s (+18 %) |
| Qwen3.8-Flash-Next, 2 cards, 10K prompt (`FLASH_PFB_BIG` 10240 instead of 8192), with GPU P2P | 4,279 tok/s | 4,962 tok/s (+16 %) |
| the same without P2P | 3,243 tok/s | 3,964 tok/s (+22 %) |
| Qwen3.8-27B, 2 cards without P2P, prefill 10K / 90K (host-staged copy-engine all-reduce, `QE_HOST_CE_2C`) | 3,982 / 3,243 tok/s | 4,585 / 3,629 tok/s (+15 % / +12 %) |

The Flash-Next 2-card split changes greedy output on long prompts. Against the old split (next-token KL on the last 512 positions): 4.5e-3 on a 16K and 1.8e-2 on a 100K source-code prompt, top-1 agreement 508 of 512 on both. The new split is the closest to the plain chunked path and has the lower negative log-likelihood. Off-switches: `FLASH_IDX_TILE_DEC=0` / `FLASH_IDX_SELSEG_TP=0`, `FLASH_PFB_BIG=8192`, `QE_HOST_CE_2C=0`.

**Fixes and changes**
- Qwen4 with D3 forced on two cards without GPU P2P (Linux) stopped at load with "invalid argument". Fixed.
- `FLASH_XP2P=0` crashed the engine. It was an internal test switch and is now ignored with a warning.
- Model folder scan: only dangling links and non-regular files are skipped; a damaged weight file now stops the start and names the file.
- `qetop` and the web dashboard are English only (`qetop --lang pl` keeps Polish).
- Windows fixes from the port's code review: replacing or deleting files that are still open, pinned-memory accounting with `FLASH_KV=ram`, and a mapping check on every card.
- New Windows / no-P2P switches are documented in [docs/advanced.md](https://github.com/bpx03/QEngine/blob/main/docs/advanced.md).

**Windows notes**
- The installer is not code-signed. Windows SmartScreen may say "Windows protected your PC": click **More info**, then **Run anyway**. Check the download against `QEngine-2.0.0-win-x64.sha256` (`Get-FileHash` in PowerShell).
- NVIDIA RTX 30 / 40 / 50 series with a driver for CUDA 13.1 or newer. AMD and Intel graphics, graphics built into the processor, and NVIDIA cards older than the RTX 30 series are not supported (the installer names the card it found).
- Windows has no GPU P2P, so multi-card setups are somewhat slower than my Linux numbers with P2P. The panel shows the speed measured without P2P for each setup, or says none is measured yet.
- Known limit: 2 cards without peer access (e.g. most 2-card Windows boxes): if the first long prompt after a start hangs and the server exits with code 75, set the environment variable `QE_AR_RS_ROWS=0` (issue #93; no speed loss reported).
- Known limit: the panel changes of December 8 (chat starts the model by itself, real server status, thinking levels, reply stats) were tested on Linux and in the Windows build pipeline only, not yet by hand on a Windows machine. The earlier panel and installer build was tested on Windows.

**Release tests** (2.0.0 build, 3× RTX 3090 with GPU P2P, Linux; December 8, 2026)

| test | result |
|---|---|
| Build | 0 new compiler warnings vs 1.7.4; unit tests 12 of 12 |
| Same output (greedy md5 = stored references) | Qwen4-35B-A3B 5 of 5 (1 card MTP code / narrative, 1 card DFlash2, 2 cards, D3 at a 10K prompt); Qwen3.8-Flash-Next 4 of 4 (3 and 2 cards, short and 10K prompts); Qwen3.8-27B 1 of 1 |
| Start + answer ('17*23' -> '391', 0 error lines) | 8 of 8: Qwen4 A-KF on 2 cards and on 1 card, Flash-Next, 27B, DeepSeek-V4.1-Flash, GLM-5.3-Flash, gpt-oss-120B, Inkling-2-Mini (Inkling with a 400-token limit, as it always reasons first) |
| Qwen4 A-KF 2 cards, one conversation (club-3090, tok/s, narrative / code) | 395.8 / 578.7 (2 sessions × 5 runs; code runs 546-618) vs 394.9 / 602.8 on the same code before the version bump. This code point has a known wide run spread (1.7.4 on one build: 572.7 and 600.2); the only engine change in between runs only without GPU P2P |
| Qwen4 A-KF 1 card, one conversation (tok/s, narrative / code) | 292.7 / 450.8 vs 295.7 / 444.1 |
| Qwen4 A-KF 2 cards: a 249K-token needle while 3 conversations decode | found; first token 50.3 s (1.7.4: 50.2 s); 15 × 1,500 tokens decoded, 0 errors, longest pause 0.38 s |
| Qwen4 A-KF 2 cards, started with 6 GB per card taken by another process | serves (plain TP2, all experts on the cards); chat before and after the memory is freed; 0 error lines |
| Qwen4 A-KF on one 8 GB card (RTX 3090 with its memory limited) | greedy output = reference 3 of 3 (code 93.0 tok/s, narrative 78.4 tok/s, 8K prompt) |
| Qwen4 A-KF server on one 8 / 12 / 16 GB card (memory limited) | 3 of 3 start and answer '391' |
| Windows panel | panel tests 159 of 159; browser checks (Chromium + Firefox) 60 of 60 |
| Windows package | built in CI for RTX 30 / 40 / 50 (sm_86 / 89 / 120); smoke test on a Windows runner without a GPU 68 of 68 checks (the engine DLL load is skipped there: no driver); SHA-256 of the attached files verified |

Earlier, before a reboot restored GPU P2P on my machine, the same greedy checks also ran without P2P: Qwen4 4 of 4 (1 card, DFlash2, 2 cards) and Flash-Next 4 of 4 = references; that run found the D3-without-P2P load failure fixed in this release (afterwards 5 of 5).

The full next-release suite ran earlier the same day on the same engine code (before the version bump and the D3-without-P2P fix, which runs only without P2P):

| test | result |
|---|---|
| Quality, club-3090 8-pack (150 tasks, pass@1 (pass@3), thinking off / on) | Qwen4 A-KF 2 cards 115 (126) / 124 (135) (1.7.4: 113 (129) / 126 (135)); Flash-Next 3 cards 123 (132) / 126 (133) (1.7.4: 126 (135) / 125 (137)); single sampled run each |
| Several conversations, aggregate tok/s (club concurrency probe, 256 / 256 tokens) | Qwen4 A-KF 2 cards c4 / c8 / c16 866 / 1,299 / 1,662 (1.7.4: 875 / 1,295 / 1,681); 1 card c4 / c8 631 / 859 (1.7.4: 651 / 872) |
| Qwen4 A-KF 2 cards, `--max-ctx 1M`: a 1,040K-token needle while 1 conversation decodes | found; first token 268.9 s; longest decode pause 1.93 s |
| Qwen4 A-KF 2 cards: 8 conversations for 15 min mixing tool_choice, JSON schema / object, logprobs and stop sequences | 2,351 requests, 0 HTTP errors |
| Flash-Next 3 cards: a 200K-token needle while 2 conversations decode; the same mix for 5 min | found, first token 51.9 s; 545 requests, 0 HTTP errors |

```bash
docker pull ghcr.io/bpx03/qengine:latest   # = 2.0.0, text only
docker pull ghcr.io/bpx03/qengine:vision   # = 2.0.0-vision, with the image encoder
```

The Docker images are now built and pushed by the repository's GitHub Actions workflow from the release tag.

