PARALLEL SESSION NOTE (2026-12-04 21:31 MSK) -- read before processing screening entries 11, 15, 16

The previous ZCode session (sess_bd964382), resumed automatically after a context reset, changed this
directory at 21:31 and then stopped. Full note: LLM-Test/docs/plans/GPU-LAB-EXECUTION-STATE.md, top of file.

1. kv-grow.json was REPLACED (sha256 5594eeba...). The original (8ef16672...) is in backup-20261204-2136/.
   Reason (engine source, generate.cpp, condition kv_grow): --kv-grow is only turned on without --kv-resident
   and --vram-elastic, so the one-flag definition would have been a silent no-op. The new definition is one
   factor (K/V placement mode) made of three edits: --kv-grow, drop --kv-resident, drop --vram-elastic
   (factors: 3). Checked with:  run_variant.py variants/kv-grow.json --diff
2. draft-cap-24.json and draft-cap-32.json were MOVED to backup-20261204-2136/. The driver skips entries 15
   and 16 (END ... rc=1 valid=0 of 0) and goes on. Reason: --draft-cap only lowers the window
   (if (o.spec > cap) o.spec = cap); the window is --spec 8 and cannot be widened: a solo speculative window
   is limited to kVerifyNarrowT (8).

Rollback: copy the three files from backup-20261204-2136/ back into this directory.
The repo copy harness/variants/kv-grow.json (in LLM-Test) must be replaced with the new definition when
entry 11 is documented.
