#!/bin/bash
# install-freetoken2.sh — attempt 2: официальные wheels v0.2.3 (cp312 + kernel cu130), т.к.
# пинованные nightly +gbd210ed11 удалены с tag nightly (404; nightly уехал на 0ac4b1165).
# Порядок шагов повторяет install-linux.sh: venv -> wheels+accel -> src bd210ed -> патчи -> overlay .so.
set -u
export PATH=/root/.local/bin:/usr/local/cuda-13.5/bin:$PATH
LOG=/root/lab-20261206/logs/ft-install2.log
R=/root/models-dl/qwen4-freetoken-mtp/runtime
P=/root/models-dl/qwen4-freetoken-mtp/port
I=$R/runtimes/freetoken
mkdir -p "$I/tmp" "$I/cache" "$I/cache/uv"
cd "$I" || exit 1
RT=freetoken-0.2.3-cp312-cp312-manylinux_2_27_x86_64.whl
KC=freetoken_kernel_cache-0.2.3+cu130-py3-none-linux_x86_64.whl
curl -sL --fail -o "$RT" "https://github.com/FlashML-org/FreeToken/releases/download/v0.2.3/$RT"
echo "DL_RT_EXIT=$?" | tee -a "$LOG"
curl -sL --fail -o "$KC" "https://github.com/FlashML-org/FreeToken/releases/download/v0.2.3/freetoken_kernel_cache-0.2.3%2Bcu130-py3-none-linux_x86_64.whl"
echo "DL_KC_EXIT=$?" | tee -a "$LOG"
sha256sum "$RT" "$KC" >> "$LOG"
uv venv --python python3.12 "$I/venv" >> "$LOG" 2>&1
echo "VENV_EXIT=$?" >> "$LOG"
UV_CACHE_DIR="$I/cache/uv" uv pip install --python "$I/venv/bin/python" --default-index https://pypi.org/simple \
  "freetoken[accel] @ file://$I/$RT" "$I/$KC" >> "$LOG" 2>&1
echo "PIP_EXIT=$?" >> "$LOG"
[ -d "$I/freetoken-src/.git" ] || git init -q "$I/freetoken-src"
cd "$I/freetoken-src" || exit 1
git fetch -q --depth 1 https://github.com/FlashML-org/FreeToken.git bd210ed115744c02e7d4f96d61b1e4b8b34278c1 && git checkout -q --detach FETCH_HEAD
echo "SRC_EXIT=$?" >> "$LOG"
git apply "$P/freetoken-qwen4-public.patch" && git apply "$P/freetoken-qwen4-dflash2.patch"
echo "PATCH_EXIT=$?" >> "$LOG"
PYTHONPATH="$I/freetoken-src/python" "$I/venv/bin/python" - "$I/freetoken-src" >> "$LOG" 2>&1 <<'PY'
from pathlib import Path
import sys, sysconfig
wheel = Path(sysconfig.get_path("platlib")) / "freetoken"
overlay = Path(sys.argv[1]) / "python" / "freetoken"
for native in wheel.rglob("*.so"):
    dest = overlay / native.relative_to(wheel)
    if dest.parent.is_dir() and not dest.exists():
        dest.symlink_to(native)
print("overlay done", wheel)
PY
echo "OVERLAY_EXIT=$?" >> "$LOG"
PYTHONPATH="$I/freetoken-src/python" "$I/venv/bin/python" -c "import torch, triton; print('torch', torch.__version__, 'triton', triton.__version__)" >> "$LOG" 2>&1
echo "IMPORT_EXIT=$?" >> "$LOG"
"$I/venv/bin/pip" list 2>/dev/null | grep -iE "freetoken|torch|triton|flashinfer" >> "$LOG"
echo "FT2_DONE" >> "$LOG"
