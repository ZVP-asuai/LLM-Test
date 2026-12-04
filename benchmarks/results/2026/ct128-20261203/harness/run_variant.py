#!/usr/bin/env python3
"""run_variant.py — один фактор поверх контрольного harness (GPU LAB, этап оптимизации).

run_matrix.py не изменяется: его SHA-256 в summary.json остаётся контрольным. Обёртка подменяет
make_profile (config.json режима) и добавляет в session.json и summary.json описание варианта —
что именно изменено (аргументы движка, окружение, ключи config.json), идентификатор и SHA-256
файла варианта. Фактические аргументы режима run_session читает из изменённого config.json, то
есть session.json всегда содержит то, с чем движок действительно запускался.

Файл варианта (JSON):
{
  "id": "draft-cap-24",
  "hypothesis": "шире окно проверки DFlash2 — больше принятых черновиков на шаг",
  "args": {"--draft-cap": "24"},     # заменить значение флага или добавить новый; true — флаг без значения
  "env": {"STRATA_…": "1"},          # добавить / заменить переменную окружения движка
  "config": {"…": …},                # прочие ключи config.json уровня Control
  "factors": 1                       # сколько правок составляют один фактор (по умолчанию 1)
}
Значение null (false) — убрать флаг, переменную или ключ.

Версия движка — тоже один фактор (раздел engine, считается одной правкой):
  "engine": {"control": "<каталог пакета strata-control>", "exe": "<двоичный файл движка>",
             "sha256": "<SHA-256 файла exe>", "lib_dirs": ["…"]}     # lib_dirs — необязательно
Обёртка подменяет каталог Control, замороженный файл и его ожидаемый хеш (то есть контрольный harness сам
сверяет хеш нового файла перед запуском); базовый config.json (проверенная конфигурация) с новыми значениями
пишется во временный файл, исходный не меняется. exe, cwd и lib_dirs попадают в config.json режима, поэтому
session.json и config.json содержат то, с чем движок действительно запускался.

Правило одного фактора: число правок (флаги + переменные + ключи; раздел engine — одна правка) должно
равняться factors, иначе отказ до запуска. Список ядер пула и число воркеров — два изменения одного фактора.
Профиль из нескольких подтверждённых правок (GOLDEN / FINAL): "factors": "auto" — число правок не задаётся,
а вычисляется и попадает в описание (changes); ноль правок — отказ, как и раньше.

    python3 run_variant.py <файл_варианта.json> <каталог_результатов> <режимы> <каталог_вариантов> [повторов]
        [--cool-max-s=900] [--pl=…] [--cases=…] [--top-up=3]
    python3 run_variant.py <файл_варианта.json> --diff [--config=<config.json>]
        показать правки для проверяемой конфигурации; ничего не запускается, хост любой
"""
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I: каталог harness не в пути
import run_matrix as rm                                          # noqa: E402

VARIANT_KEYS = ('id', 'hypothesis', 'args', 'env', 'config', 'engine', 'factors')
# ключи, которые make_profile задаёт для режима (устройства, порт, журнал) — варианту менять нельзя;
# user_args правится только вместе с тем же флагом в args (Control накладывает user_args поверх args)
RESERVED = {'exe', 'args', 'user_args', 'env', 'gpu', 'log', 'host', 'port', 'parallel', 'no_key', 'gpu_order'}
# переменные окружения, выбирающие устройства: вариант не имеет права подменить карты режима (телеметрия и защита — по ним)
RESERVED_ENV = {'CUDA_VISIBLE_DEVICES', 'CUDA_DEVICE_ORDER'}
# раздел engine — версия движка одним фактором; обязательные поля и необязательный список каталогов библиотек
ENGINE_REQUIRED = ('control', 'exe', 'sha256')
ENGINE_KEYS = ENGINE_REQUIRED + ('lib_dirs',)


class VariantError(Exception):
    pass


def value_text(value):
    return None if value is None else str(value)


def engine_change(cfg, engine, old_hash=None):
    """Базовый config.json с другой версией движка и список правок [{key, old, new}].

    control — каталог пакета strata-control (из него запускается сервер и в нём рабочий каталог движка),
    exe — двоичный файл движка, sha256 — его ожидаемый хеш (harness сверит его перед запуском)."""
    if not isinstance(engine, dict):
        raise VariantError('engine section must be an object')
    unknown = sorted(set(engine) - set(ENGINE_KEYS))
    missing = [k for k in ENGINE_REQUIRED if not str(engine.get(k) or '').strip()]
    if unknown or missing:
        raise VariantError(f'bad engine section: unknown {unknown}, missing {missing}')
    sha = str(engine['sha256']).strip().lower()
    if not re.fullmatch(r'[0-9a-f]{64}', sha):
        raise VariantError('engine sha256 must be 64 hex digits')
    out = dict(cfg)
    out['exe'] = str(engine['exe'])
    out['cwd'] = str(engine['control'])
    diff = [{'key': 'control', 'old': cfg.get('cwd'), 'new': out['cwd']},
            {'key': 'exe', 'old': cfg.get('exe'), 'new': out['exe']},
            {'key': 'sha256', 'old': old_hash, 'new': sha}]
    if 'lib_dirs' in engine:
        dirs = [str(x) for x in engine['lib_dirs']]
        if not dirs:
            raise VariantError('engine lib_dirs must list at least one directory')
        out['lib_dirs'] = dirs
        diff.append({'key': 'lib_dirs', 'old': cfg.get('lib_dirs'), 'new': dirs})
    return out, diff


def apply_args(args, changes):
    """Новый список аргументов и список правок: [{flag, old, new}].
    Значение true — флаг без значения, null/false — убрать, иначе — текст значения (как у Control: 16 и "16" одно и то же)."""
    out, diff = [str(a) for a in args], []
    for flag, value in changes.items():
        if not flag.startswith('--') or ' ' in flag:
            raise VariantError(f'bad flag {flag!r}')
        bare = value is True
        new = None if value is None or value is False else str(value)
        record = {'flag': flag, 'old': None, 'new': True if bare else new}
        if flag in out:
            i = out.index(flag)
            has_value = i + 1 < len(out) and not out[i + 1].startswith('--')
            if has_value:
                record['old'] = out[i + 1]
            if new is None and not bare:
                del out[i:(i + 2 if has_value else i + 1)]
            elif bare:
                if has_value:
                    del out[i + 1]
            elif has_value:
                out[i + 1] = new
            else:
                out.insert(i + 1, new)
        elif new is None and not bare:
            raise VariantError(f'{flag}: not in the tested config, nothing to drop')
        else:
            out += [flag] if bare else [flag, new]
        diff.append(record)
    return out, diff


def apply_variant(cfg, variant, engine_diff=None):
    """(новый config.json, описание варианта) для одного фактора; проверяет правило одного фактора.

    engine_diff — правки версии движка из engine_change(): сам config.json режима их уже содержит (базовый
    config.json подменён в main), в описание они идут отдельным полем и считаются одной правкой."""
    out = dict(cfg)
    changes = variant.get('args') or {}
    args = [str(a) for a in cfg.get('args') or []]
    user = [str(a) for a in cfg.get('user_args') or []]
    # Control при каждом старте кладёт user_args поверх args (strata_control/user_args.py: merge) — флаг из user_args
    # вернул бы старое значение. Те же флаги правятся и там, иначе config.json врал бы о том, с чем движок запускался.
    in_user = {flag: value for flag, value in changes.items() if flag in user}
    only_user = {f for f, v in in_user.items() if (v is None or v is False) and f not in args}   # флаг был только в user_args
    out['args'], args_diff = apply_args(args, {f: v for f, v in changes.items() if f not in only_user})
    synced = []
    if in_user:
        out['user_args'], user_diff = apply_args(user, in_user)
        known = {d['flag'] for d in args_diff}
        args_diff += [d for d in user_diff if d['flag'] not in known]
        synced = sorted(in_user)
    env = dict(cfg.get('env') or {})
    bad_env = sorted(set(variant.get('env') or {}) & RESERVED_ENV)
    if bad_env:
        raise VariantError(f'env variables choose the mode GPUs: {bad_env}')
    env_diff = []
    for name, value in (variant.get('env') or {}).items():
        env_diff.append({'name': name, 'old': env.get(name), 'new': value_text(value)})
        if value is None:
            env.pop(name, None)
        else:
            env[name] = str(int(value)) if isinstance(value, bool) else str(value)
    out['env'] = env
    bad = sorted(set(variant.get('config') or {}) & RESERVED)
    if bad:
        raise VariantError(f'config keys belong to the mode: {bad}')
    config_diff = [{'key': k, 'old': out.get(k), 'new': v} for k, v in (variant.get('config') or {}).items()]
    out.update(variant.get('config') or {})
    engine_diff = list(engine_diff or [])
    total = len(args_diff) + len(env_diff) + len(config_diff) + (1 if engine_diff else 0)
    auto = variant.get('factors') == 'auto'       # профиль из нескольких правок (GOLDEN): число не задаётся, а фиксируется
    if (not auto and total != int(variant.get('factors', 1))) or total == 0:
        raise VariantError(f'{total} change(s) in variant, factors={variant.get("factors", 1)}')
    return out, {'id': variant['id'], 'hypothesis': variant.get('hypothesis', ''),
                 'args': args_diff, 'env': env_diff, 'config': config_diff, 'engine': engine_diff,
                 'changes': total,
                 'user_args_synced': synced,               # флаги, правка которых перенесена и в user_args
                 # False — значения совпали с контрольными (повтор контроля для оценки разброса между запусками)
                 'effective': any(r['old'] != r['new'] for r in args_diff + env_diff + config_diff + engine_diff)}


def load_variant(path):
    variant = json.loads(Path(path).read_text(encoding='utf-8'))
    unknown = sorted(set(variant) - set(VARIANT_KEYS))
    if unknown or not isinstance(variant.get('id'), str) or not variant['id']:
        raise VariantError(f'bad variant file {path}: unknown keys {unknown}, id missing')
    return variant


def variant_make_profile(original, variant, engine_diff=None):
    """make_profile с подменой: после контрольной сборки config.json в него вносится правка. engine_diff — правки
    версии движка из install_engine(): без них вариант «только движок» не проходит правило одного фактора
    (04.12 23:04, смоук этапа 2: config.json режима уже содержал новый движок, правок — ноль)."""
    def make_profile(mode, s):
        directory, file = original(mode, s)
        cfg, _ = apply_variant(json.loads(file.read_text()), variant, engine_diff)
        file.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))   # тот же файл: владелец и права сохраняются
        return directory, file
    return make_profile


def tagged_write_json(original, description):
    """write_json с дополнением: session.json и summary.json получают поле variant."""
    def write_json(path, obj):
        if isinstance(obj, dict) and Path(path).name in ('session.json', 'summary.json'):
            obj['variant'] = dict(description)
        return original(path, obj)
    return write_json


def engine_of(cfg, variant, base_cfg=None):
    """(config.json с версией движка из раздела engine, список правок); без раздела — (cfg, []).

    Ожидаемый хеш прежнего файла известен harness только для его собственного замороженного файла (base_cfg),
    для другого config.json в правках будет None."""
    engine = variant.get('engine')
    if not engine:
        return cfg, []
    base = json.loads(rm.CONFIG.read_text()) if base_cfg is None else base_cfg
    return engine_change(cfg, engine, rm.HASH if cfg.get('exe') == base.get('exe') else None)


def diff_lines(cfg, variant):
    cfg, engine_diff = engine_of(cfg, variant)
    out, description = apply_variant(cfg, variant, engine_diff)
    lines = [f'variant {description["id"]}: {description["hypothesis"]}']
    lines += [f'  arg  {d["flag"]}: {d["old"]} -> {d["new"]}' for d in description['args']]
    lines += [f'  env  {d["name"]}: {d["old"]} -> {d["new"]}' for d in description['env']]
    lines += [f'  cfg  {d["key"]}: {d["old"]} -> {d["new"]}' for d in description['config']]
    lines += [f'  engine {d["key"]}: {d["old"]} -> {d["new"]}' for d in description['engine']]
    return lines, out


def install_engine(variant):
    """Раздел engine варианта → подмена в контрольном harness: CONTROL, HASH и базовый config.json (временный
    файл). Возвращает (правки, путь временного файла или None). Исходные файлы не меняются."""
    engine_diff, temp = [], None
    if variant.get('engine'):
        base = json.loads(rm.CONFIG.read_text())
        patched, engine_diff = engine_of(base, variant, base)
        control = Path(str(variant['engine']['control']))
        if not (control / 'python/bin/python3.12').exists() or not (control / 'serve').is_dir():
            raise VariantError(f'{control} is not a strata-control package (no python/bin/python3.12 or serve/)')
        if not Path(patched['exe']).is_file():
            raise VariantError(f'engine exe not found: {patched["exe"]}')
        fd, temp = tempfile.mkstemp(prefix=f'config-tested-{variant["id"]}-', suffix='.json')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(json.dumps(patched, ensure_ascii=False, indent=2))
        rm.CONFIG, rm.CONTROL, rm.HASH = Path(temp), control, str(variant['engine']['sha256']).strip().lower()
    return engine_diff, temp


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0].startswith('--'):
        raise SystemExit(__doc__)
    variant = load_variant(argv[0])
    rest = argv[1:]
    if rest and rest[0] == '--diff':
        config = Path(next((a.split('=', 1)[1] for a in rest[1:] if a.startswith('--config=')), rm.CONFIG))
        lines, _ = diff_lines(json.loads(config.read_text()), variant)
        print('\n'.join(lines))
        return 0
    engine_diff, temp = install_engine(variant)
    try:
        _, description = apply_variant(json.loads(rm.CONFIG.read_text()), variant, engine_diff)
        description['file'] = Path(argv[0]).name
        description['file_sha256'] = hashlib.sha256(Path(argv[0]).read_bytes()).hexdigest()
        description['wrapper_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        description['control_harness_sha256'] = hashlib.sha256(Path(rm.__file__).read_bytes()).hexdigest()
        rm.make_profile = variant_make_profile(rm.make_profile, variant, engine_diff)
        rm.write_json = tagged_write_json(rm.write_json, description)
        print(f'VARIANT {description["id"]}: ' + json.dumps(description, ensure_ascii=False), flush=True)
        sys.argv = [str(Path(rm.__file__).name)] + rest       # дальше — контрольный harness без изменений
        rm.main()
    finally:
        if temp is not None:
            os.unlink(temp)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
