#!/usr/bin/env python3
"""make_variants.py — свежие варианты контрольных промптов для повторов baseline (GPU LAB, этап 1).

Структура задачи, заголовок, позиции якорей и число строк — как в фикстурах 30.11
(build-heldout.py); меняется только seed: другие значения в строках, другие якоря,
и первая строка «Series <seed>.», чтобы общее начало промпта с оригиналом было нулевым.
Число токенов сверяется токенайзером Strata с оригиналом.

Запуск (python из состава Control — в нём есть модуль regex):
    taskset -c 52 <control>/python/bin/python3.12 make_variants.py <каталог_вариантов> [повторов=4]
"""
import hashlib
import json
import sys
from pathlib import Path

TOOLS = Path("/opt/strata-0221/.local/share/strata/terminal/0.1.67/tools")
sys.path.insert(0, str(TOOLS))
import strata_tokenizer as ST  # noqa: E402

HELDOUT = Path("/var/lib/strata-data/ct128-lab-20261130/qwen-256k/integration-qualification/heldout")
TOKDIR = Path("/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer")
TARGETS = [8192, 32768, 65536, 131072, 196608, 260000]   # как в build-heldout.py
CASES = ("32k", "128k", "253k")
POSITIONS = [0.023, 0.177, 0.309, 0.438, 0.574, 0.747, 0.881, 0.976]

HEADER = (
    "Independent synthetic PLC historian archive for long-context retrieval validation.\n"
    "Ordinary rows begin with R. Anchor rows begin with ANCHOR. Only the eight ANCHOR rows contain requested keys.\n"
    "Read the entire archive. Return every ANCHOR row in its original order. Copy id and check exactly.\n"
    "Return only one JSON object with exactly this shape: {\"anchors\":[{\"id\":\"...\",\"check\":\"...\"}],\"digest\":12345678}.\n"
    "Do not return ordinary rows. Do not infer missing values.\n"
    "Compute digest as the sum of the eight 8-digit numeric prefixes before -K, modulo 100000000.\n"
    "ARCHIVE BEGIN\n"
)
FOOTER = (
    "ARCHIVE END\n"
    "Task: extract the eight ANCHOR records in order and compute the specified digest. JSON only.\n"
)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def make_anchors(target, seed):
    anchors = []
    for j in range(8):
        ident = f"CTX{target // 1024:03d}-{seed:02d}-{j + 1:02d}"
        check = f"{(target * 53 + seed * 9161 + j * 1299709) % 100000000:08d}-K{j + 1}"
        anchors.append({"id": ident, "check": check})
    expected = {"anchors": anchors, "digest": sum(int(a["check"].split("-")[0]) for a in anchors) % 100000000}
    return anchors, expected


def render(n, seed, anchors):
    anchor_at = {int(round((n - 1) * pos)): a for pos, a in zip(POSITIONS, anchors)} if n else {}
    lines = []
    for i in range(n):
        a = anchor_at.get(i)
        if a:
            lines.append(f"ANCHOR|id={a['id']}|check={a['check']}\n")
        else:
            unit = (i * 7 + seed) % 97
            pressure = (i * 13 + seed * 3) % 101
            flow = (i * 17 + seed * 5) % 101
            mode = "RUN" if (i + seed) % 3 else "STOP"
            quality = "GOOD" if (i + seed) % 11 else "BAD"
            lines.append(f"R{i + 1:06d}|U={unit:02d}|P={pressure:03d}|F={flow:03d}|M={mode}|Q={quality}\n")
    return HEADER + "".join(lines) + FOOTER


def main():
    out = Path(sys.argv[1])
    reps = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    out.mkdir(parents=True, exist_ok=False)
    vocab = json.loads((TOKDIR / "vocab.json").read_text())
    tokens = [None] * len(vocab)
    for text, idx in vocab.items():
        tokens[idx] = text
    cfg = json.loads((TOKDIR / "tokenizer.json").read_text())
    tok = ST.Tokenizer(tokens, (TOKDIR / "merges.txt").read_text().split("\n"),
                       json.loads((TOKDIR / "token_type.json").read_text()),
                       cfg.get("pre") or "qwen35", cfg.get("special_ids") or None)
    heldout = json.loads((HELDOUT / "manifest.json").read_text())
    rows_by_name = {c["name"]: c["rows"] for c in heldout["cases"]}
    manifest = {"source": str(HELDOUT), "reps": reps, "cases": []}
    for name in CASES:
        target = next(t for t in TARGETS if f"{t // 1024}k" == name)
        base = 137 + TARGETS.index(target) * 23            # seed оригинала из build-heldout.py
        original = (HELDOUT / f"prompt-{name}.txt").read_text()
        original_tokens = len(tok.encode(original))
        entry = {"name": name, "target_body_tokens": target, "rows": rows_by_name[name],
                 "original_seed": base, "original_sha256": sha(original),
                 "original_body_tokens": original_tokens, "variants": []}
        for rep in range(1, reps + 1):
            seed = base + 111 * rep
            anchors, expected = make_anchors(target, seed)
            body = f"Series {seed}.\n" + render(rows_by_name[name], seed, anchors)
            answer = json.dumps(expected, separators=(",", ":"))
            (out / f"prompt-{name}-v{rep}.txt").write_text(body)
            (out / f"expected-{name}-v{rep}.json").write_text(answer)
            count = len(tok.encode(body))
            entry["variants"].append({"rep": rep, "seed": seed, "body_tokens": count,
                                      "delta_vs_original": count - original_tokens,
                                      "prompt_sha256": sha(body), "expected_sha256": sha(answer)})
            print(f"{name} rep {rep} seed {seed}: {count} tokens (delta {count - original_tokens})", flush=True)
        manifest["cases"].append(entry)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("COMPLETE " + str(out / "manifest.json"), flush=True)


if __name__ == "__main__":
    main()
