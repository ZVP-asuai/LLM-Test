#!/usr/bin/env python3
"""run_quality_variant.py — набор качества с профилем или версией движка из файла варианта.

Файл варианта — тот же, что для run_variant.py (id, hypothesis, args, env, config, engine; factors — число
или "auto" для профиля из нескольких подтверждённых правок). Всё остальное — run_quality.py без изменений:
задания, автопроверка, стенд, телеметрия, защитный останов. Как и в run_variant.py, подменяются make_profile
(правки вносятся в config.json режима), каталог Control и ожидаемый хеш движка (раздел engine), а session.json
и summary.json получают поле variant — что именно изменено относительно проверенной конфигурации.

    <python из Control> -I run_quality_variant.py <файл_варианта.json> <каталог_результатов> <режимы>
        [--cool-max-s=900] [--pl=…] [--tasks=…] [--reps=1]
"""
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I: каталог harness не в пути
import run_matrix as rm                                          # noqa: E402
import run_quality as rq                                         # noqa: E402
import run_variant as rv                                         # noqa: E402


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0].startswith('--'):
        raise SystemExit(__doc__)
    variant = rv.load_variant(argv[0])
    rest = argv[1:]
    engine_diff, temp = rv.install_engine(variant)
    try:
        _, description = rv.apply_variant(json.loads(rm.CONFIG.read_text()), variant, engine_diff)
        description['file'] = Path(argv[0]).name
        description['file_sha256'] = hashlib.sha256(Path(argv[0]).read_bytes()).hexdigest()
        description['wrapper_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        description['control_harness_sha256'] = hashlib.sha256(Path(rm.__file__).read_bytes()).hexdigest()
        rm.make_profile = rv.variant_make_profile(rm.make_profile, variant, engine_diff)   # правки движка — как в run_variant.py
        rm.write_json = rv.tagged_write_json(rm.write_json, description)
        print(f'VARIANT {description["id"]}: ' + json.dumps(description, ensure_ascii=False), flush=True)
        sys.argv = [str(Path(rq.__file__).name)] + rest
        rq.main()
    finally:
        if temp is not None:
            os.unlink(temp)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
