#!/usr/bin/env python3
"""run_quality.py — независимый набор качества (MASTER TASK, п. 7) на конфигурациях baseline.

Стенд взят из run_matrix.py без изменений: профиль и запуск движка, телеметрия 0.5 с, защитный останов
(68 C, RAM < 10 GiB, чужой процесс на карте режима, сбой движка, изменение набора карт), охлаждение перед
каждым запросом, сохранение после каждого запроса, атомарная запись итогов. Задания и автопроверка —
quality_tasks.py. Отличия от baseline: ответ приходит целиком (без потока), поэтому время до первого
токена не измеряется — фиксируются время запроса, usage и строка журнала движка; бюджет вывода 4096 токенов
на рассуждение и ответ. Задание сдано, только если ответ верный, рассуждение было и ответ не обрезан.
Сбой запроса (ошибка сервера, неполный ответ, таймаут) — незачёт задания с записью ошибки в detail; режим
останавливается, если после сбоя API не отвечает, журнал движка подозрителен, сработала защита или неудачных
запросов подряд два.
Охлаждение, не достигнутое за отведённое время, не делает ответ неверным — оно записывается в строке запроса;
три таких подряд — останов последовательности (как в baseline).

    <python из Control> -I run_quality.py <каталог_результатов> <режимы через запятую>
        [--cool-max-s=900] [--pl=1:300,5:320,6:320] [--tasks=code-rules,...] [--reps=1]
    <python из Control> -I run_quality.py --count-tokens <выходной_json> [--rows=4660]
        (число токенов промпта каждого задания теми же шаблоном и токенизатором; модель не запускается)
"""
import fcntl
import hashlib
import http.client
import json
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I: каталог harness не в пути
import quality_tasks as qt                                     # noqa: E402
import run_matrix as rm                                        # noqa: E402

HTTPException = http.client.HTTPException
UNIT_PREFIX = 'ct128-gpulab-q-'
REQUEST_TIMEOUT = 3600
REQUEST_STREAK = 2                                           # неудачных запросов подряд — останов режима (движок завис)
BACK = ('content', 'reasoning_chars', 'tool_calls', 'finish', 'usage', 'total_s')   # что задание видит о своём запросе


class Abort(RuntimeError):
    """Останов режима целиком: защита, подозрительный журнал движка, охлаждение не достигнуто трижды подряд."""


class RequestFailed(RuntimeError):
    """Запрос не выполнен на стороне сервера/сети (HTTP-ошибка, таймаут, неполный ответ): незачёт задания."""


def payload_for(messages, cap, thinking, tools=None, tool_choice=None):
    """Тело запроса /v1/chat/completions: greedy, тот же reasoning effort, что в baseline."""
    payload = dict(messages=messages, max_tokens=cap or qt.CAP, temperature=0, stream=False,
                   chat_template_kwargs={'enable_thinking': thinking,
                                         'reasoning_effort': 'xhigh' if thinking else 'none'})
    if tools:
        payload['tools'] = tools
    if tool_choice:
        payload['tool_choice'] = tool_choice
    return payload


def text_of(content):
    """content бывает строкой, None или списком частей — приводится к строке."""
    if isinstance(content, list):
        return ''.join(str(part.get('text', '')) if isinstance(part, dict) else str(part) for part in content)
    return content or ''


def parse_response(body, started, wall_start):
    """Разбор ответа без потока. Ошибка сервера или неполный ответ — RequestFailed."""
    if body.get('error'):
        raise RequestFailed(str(body['error']))
    choices = body.get('choices') or []
    if not choices or not body.get('usage') or not choices[0].get('finish_reason'):
        raise RequestFailed('incomplete API response')
    choice = choices[0]
    message = choice.get('message') or {}
    ended, wall_end = time.monotonic(), time.time()
    reasoning = message.get('reasoning') or message.get('reasoning_content') or ''
    content = text_of(message.get('content'))
    return {'content': content, 'reasoning': reasoning if isinstance(reasoning, str) else '',
            'reasoning_chars': len(reasoning) if isinstance(reasoning, str) else 0,
            'tool_calls': message.get('tool_calls'), 'finish': choice['finish_reason'], 'usage': body['usage'],
            'total_s': round(ended - started, 3), 'answer_sha256': rm.sha(content),
            't_start': round(started - rm.T0, 3), 't_end': round(ended - rm.T0, 3),
            'wall_start': round(wall_start, 3), 'wall_end': round(wall_end, 3)}


def save_request(directory, name, payload):
    """Тело запроса файлом в каталоге режима (подкаталог prompts создаётся при первом запросе);
    возвращает относительное имя для строки requests.jsonl."""
    path = Path(directory) / name
    path.parent.mkdir(exist_ok=True)
    rm.write_json(path, payload)
    return path.relative_to(Path(directory)).as_posix()


def file_sha(path):
    with Path(path).open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def run_session(mode, opts, tasks):
    present = set(rm.sample())
    unknown = present - set(rm.UUID.values()) - rm.FOREIGN
    if unknown:
        raise RuntimeError(f'unexpected GPUs visible in CT128: {sorted(unknown)}')
    missing = [s for s in rm.SLOTS[mode] if rm.UUID[s] not in present]
    if missing:
        return {'mode': mode, 'skipped': f'GPU not passed to CT128: slot(s) {missing}', 'complete': True,
                'visible_slots': sorted(rm.SLOT_OF[u] for u in present if u in rm.SLOT_OF)}
    uuids = [rm.UUID[s] for s in rm.SLOTS[mode]]
    waited = rm.wait_free(uuids)
    if not waited['reached']:
        raise RuntimeError(f'{mode}: cards did not become free in {waited["timeout_s"]} s: {waited["final"]}')
    initial = rm.precondition(mode, present)
    rep_before = rm.replays()
    directory, config_path = rm.make_profile(mode, initial)
    cfg = json.loads(config_path.read_text())
    args = cfg['args']
    pool = [rm.cpus().index(int(c)) for c in args[args.index('--pool-cores') + 1].split(',')]
    stop_event = threading.Event()
    rm.T0 = time.monotonic()
    rm.server_start(mode, directory, config_path)
    dmon_log = (directory / 'dmon.txt').open('w')
    dmon = subprocess.Popen(['taskset', '-c', '50', 'nvidia-smi', 'dmon', '-s', 'pucvmet', '-d', '1', '-o', 'DT'],
                            stdout=dmon_log, stderr=subprocess.STDOUT)
    monitor = rm.Monitor(directory, mode, present, stop_event)
    monitor.thread.start()
    url = f'http://127.0.0.1:{rm.PORT[mode]}/v1/chat/completions'
    session = {'mode': mode, 'slots': list(rm.SLOTS[mode]), 'uuids': uuids, 'unit': rm.unit(mode), 'port': rm.PORT[mode],
               'started': datetime.now().astimezone().isoformat(), 'directory': str(directory), 'wait_free': waited,
               'power_limit_w': {str(rm.SLOT_OF[u]): float(initial[u]['limit_w']) for u in uuids},
               'visible_slots': sorted(rm.SLOT_OF[u] for u in present if u in rm.SLOT_OF),
               'sensors_unavailable': sorted(set(rm.SENSORS_UNAVAILABLE)),
               'kernel_log': 'NOT AVAILABLE (LXC: dmesg читается на HOST)',
               'kmd_version': rm.kmd_version(),
               'engine_args': args, 'engine_env': cfg.get('env'),
               'limits': {'context_tokens': rm.CONTEXT, 'max_output_tokens': qt.CAP, 'thermal_stop_c': rm.STOP_C,
                          'cooldown_target_c': rm.COOL_C, 'cooldown_max_s': opts['cool_max_s'],
                          'coverage_min_pct': rm.COVERAGE_MIN, 'temperature_cool_fail_streak': rm.COOL_FAILS},
               'replays_before': {u: rep_before.get(u) for u in uuids}, 'cold_start': {}, 'results': [],
               'tasks': [t.id for t in tasks], 'reps': opts['reps'], 'complete': False}
    index_to_uuid = {initial[u]['index']: u for u in initial}
    state = {'task': 'warmup', 'rep': 0, 'step': 0, 'log_offset': 0, 'cool_fails': 0, 'fail_streak': 0}
    requests_file, results_file = directory / 'requests.jsonl', directory / 'results.jsonl'

    def request(messages, cap=None, thinking=True, tools=None, tool_choice=None):
        state['step'] += 1
        cool = rm.cooldown(monitor, uuids, rm.COOL_C, opts['cool_max_s'])
        payload = payload_for(messages, cap, thinking, tools, tool_choice)
        # тело запроса — отдельным файлом до отправки: по нему effort_check.py восстанавливает промпт токен-в-токен
        request_file = save_request(directory, f'prompts/{state["task"]}-r{state["rep"]}-s{state["step"]}.json', payload)
        req = urllib.request.Request(url, json.dumps(payload).encode(), {'Content-Type': 'application/json'})
        started, wall_start = time.monotonic(), time.time()
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as response:
                row = parse_response(json.load(response), started, wall_start)
        except (OSError, ValueError, HTTPException) as exc:      # HTTP-ошибка, таймаут, разрыв, битый JSON
            raise RequestFailed(f'{type(exc).__name__}: {exc}') from exc
        engine, state['log_offset'] = rm.engine_delta(directory / 'engine.log', state['log_offset'])
        row['whole'] = rm.window_stats(monitor, row['t_start'], row['t_end'], uuids, pool)
        row['pcie_traffic'] = rm.dmon_traffic(directory / 'dmon.txt', uuids, index_to_uuid, row)
        row.update(task=state['task'], rep=state['rep'], step=state['step'], cooldown=cool, engine=engine,
                   request_sha256=rm.sha(json.dumps(payload, ensure_ascii=False, sort_keys=True)), request_file=request_file,
                   roles=[m['role'] for m in messages], max_tokens=payload['max_tokens'], thinking=thinking,
                   tools_defined=bool(tools), tool_choice=tool_choice,
                   reasoning_effort_requested=payload['chat_template_kwargs']['reasoning_effort'])
        rm.record(requests_file, row)
        prompt = (engine.get('prompt') or {})
        print(f'REQUEST {mode} {state["task"]} r{state["rep"]} step {state["step"]} finish={row["finish"]} '
              f'prompt={row["usage"].get("prompt_tokens")} reused={prompt.get("reused")} '
              f'completion={row["usage"].get("completion_tokens")} reasoning_chars={row["reasoning_chars"]} '
              f'cool={cool["reached"]}/{cool["wait_s"]}s total={row["total_s"]} '
              f'core_max={[row["whole"]["gpu"][u]["core_max_c"] for u in uuids]}', flush=True)
        if engine['suspicious']:
            raise Abort('suspicious engine log: ' + engine['suspicious'][0])
        if monitor.guard:
            raise Abort('guard: ' + monitor.guard)
        state['fail_streak'] = 0
        state['cool_fails'] = state['cool_fails'] + 1 if not cool['reached'] else 0
        if state['cool_fails'] >= rm.COOL_FAILS:
            raise Abort(f'cooldown to {rm.COOL_C} C not reached {rm.COOL_FAILS} times in a row')
        return {key: row[key] for key in BACK}

    def skip_log():
        """Строки журнала неудачного запроса не попадают в дельту следующего; подозрительные — останов режима."""
        engine, state['log_offset'] = rm.engine_delta(directory / 'engine.log', state['log_offset'])
        if engine['suspicious']:
            raise Abort('suspicious engine log: ' + engine['suspicious'][0])

    def save_result(task, rep, passed, detail, began, wall_began):
        """Строка results.jsonl после задания (в том числе незачтённого из-за сбоя запроса) — сразу на диск."""
        result = {'task': task.id, 'context': task.context, 'rep': rep, 'passed': bool(passed), 'detail': detail,
                  'requests': state['step'], 'total_s': round(time.monotonic() - began, 1),
                  'wall_start': round(wall_began, 3), 'finished': datetime.now().astimezone().isoformat()}
        rm.record(results_file, result)
        session['results'].append(f'{task.id}/r{rep}' + ('' if passed else ' FAIL'))
        rm.write_json(directory / 'session.json', session)
        print(f'QUALITY {mode} {task.id} r{rep} passed={passed} requests={state["step"]} '
              f'total={result["total_s"]}s', flush=True)

    try:
        for _ in range(240):
            try:
                rm.fetch(rm.PORT[mode], '/v1/models', 2)
                break
            except (OSError, ValueError):
                time.sleep(0.5)
        else:
            raise RuntimeError(f'{mode}: no model API')
        session['cold_start']['api_up_s'] = round(time.monotonic() - rm.T0, 2)
        print(f'{mode} api up after {session["cold_start"]["api_up_s"]} s', flush=True)
        warm = request([qt.user('Reply exactly PONG.')], cap=32, thinking=False)
        if 'PONG' not in warm['content'].upper():
            raise RuntimeError(f'{mode}: warmup incorrect: {warm["content"]!r}')
        health = rm.fetch(rm.PORT[mode], '/health')
        (directory / 'health-after-load.json').write_text(json.dumps(health, ensure_ascii=False, indent=2))
        session['cold_start'].update(warmup_total_s=warm['total_s'], cold_start_s=round(time.monotonic() - rm.T0, 2),
                                     health=health)
        load_lines, state['log_offset'] = rm.engine_delta(directory / 'engine.log', 0)
        session['engine_load_lines'] = [line for line in load_lines['lines'] if any(k in line for k in rm.LOAD_KEYS)]
        session['suspicious'] = load_lines['suspicious']
        print(f'{mode} ready context={health.get("max_context")} cold_start={session["cold_start"]["cold_start_s"]} s',
              flush=True)
        for rep in range(opts['reps']):
            for task in tasks:
                state.update(task=task.id, rep=rep, step=0)
                began, wall_began = time.monotonic(), time.time()
                try:
                    passed, detail = task.run(request)
                except Abort:
                    raise
                except RequestFailed as exc:                  # сбой запроса = незачёт задания, а не конец режима
                    state['fail_streak'] += 1
                    print(f'REQUEST_FAILED {mode} {task.id} r{rep} step {state["step"]} {exc}', flush=True)
                    save_result(task, rep, False, {'error': str(exc), 'requests': state['step']}, began, wall_began)
                    skip_log()
                    try:
                        rm.fetch(rm.PORT[mode], '/v1/models', 5)
                    except (OSError, ValueError):
                        raise RuntimeError(f'{mode}: model API is down after a failed request: {exc}') from exc
                    if state['fail_streak'] >= REQUEST_STREAK:
                        raise RuntimeError(f'{mode}: {state["fail_streak"]} request failures in a row, last: {exc}')
                    continue
                save_result(task, rep, passed, detail, began, wall_began)
    except KeyboardInterrupt:
        session['error'] = session['interrupted'] = 'interrupted by signal'
        print(f'SESSION_INTERRUPTED {mode}', flush=True)
    except Exception as exc:
        session['error'] = repr(exc)
        print(f'SESSION_ERROR {mode} {exc!r}', flush=True)
    finally:
        stop_event.set()
        monitor.thread.join(timeout=20)
        dmon.terminate()
        dmon.wait(timeout=10)
        dmon_log.close()
        session['engine_stop'] = rm.stop_unit(rm.unit(mode))
        if session['engine_stop'] == 'still_running':
            session['error'] = session.get('error') or f'engine unit {rm.unit(mode)} still running after SIGKILL'
        time.sleep(3)
        try:
            final = rm.sample()
            rep_after = rm.replays()
            session['after'] = {'gpu': {u: {'core_c': final[u]['core_c'], 'mem_used_mib': final[u]['mem_used_mib']}
                                        for u in uuids},
                                'replays': {u: rep_after.get(u) for u in uuids}, 'ram_avail_mib': rm.ram_mib()}
            session['replays_delta'] = rm.replay_delta(session['replays_before'], session['after']['replays'])
        except Exception as exc:
            session['after'] = {'error': repr(exc)}
        session['telemetry_errors'] = monitor.errors
        session['foreign_processes_other_gpus'] = monitor.foreign_other[:50]
        session['guard'] = monitor.guard
        session['finished'] = datetime.now().astimezone().isoformat()
        session['complete'] = 'error' not in session
    rm.write_json(directory / 'session.json', session)
    return session


class Captured(Exception):
    """Фиктивный request выбрасывает её, получив первый запрос задания."""


def first_messages(task):
    """Сообщения и tools первого запроса задания — перехватываются фиктивным request (без модели)."""
    seen = {}

    def fake(messages, cap=None, thinking=True, tools=None, tool_choice=None):
        seen.update(messages=messages, tools=tools)
        raise Captured()

    try:
        task.run(fake)
    except Captured:
        pass
    return seen['messages'], seen['tools']


def count_tokens(out, rows):
    """Число токенов промпта каждого задания теми же шаблоном и токенизатором, что применяет сервер."""
    import effort_check as ec
    qt.LONG_ROWS = rows
    control = Path(rm.CONTROL)
    ec.add_control_paths(control)
    from serve.frontend import ChatTemplate
    tpath = Path(rm.TOKENIZER)
    tok = ec.load_tokenizer(tpath)
    template = ChatTemplate(tpath / 'chat_template.jinja')
    items = []
    for task in qt.build_tasks():
        messages, tools = first_messages(task)
        rendered = template.render(messages, tools=tools, enable_thinking=True, reasoning_effort='xhigh')
        items.append({'task': task.id, 'context': task.context, 'tokens': len(tok.encode(rendered, parse_special=True)),
                      'chars': len(rendered)})
        print(f'{task.id}: {items[-1]["tokens"]} tokens ({items[-1]["chars"]} chars)', flush=True)
    res = {'long_rows': rows, 'template_sha256': ec.sha(tpath / 'chat_template.jinja'), 'items': items,
           'window_128k': 131072, 'context': rm.CONTEXT, 'output_cap': qt.CAP}
    rm.write_json(out, res)
    return res


def parse_args(argv):
    """Именованные: --count-tokens (с позиционным выходным json), --rows, --cool-max-s, --pl, --tasks, --reps."""
    positional, opts = [], {'reps': 1, 'cool_max_s': rm.COOL_MAX_S, 'pl': {}, 'tasks': [t.id for t in qt.build_tasks()],
                            'rows': qt.LONG_ROWS}
    for a in argv:
        if a.startswith('--'):
            key, _, value = a[2:].partition('=')
            key = key.replace('-', '_')
            if key == 'count_tokens':
                opts['count_tokens'] = True
            elif not value:
                raise SystemExit(f'option {a} needs a value')
            elif key == 'pl':
                try:
                    opts['pl'] = {int(x.split(':')[0]): float(x.split(':')[1]) for x in value.split(',')}
                except (ValueError, IndexError):
                    raise SystemExit(f'bad option {a}: expected --pl=1:300,5:320') from None
            elif key == 'tasks':
                opts['tasks'] = value.split(',')
            elif key in ('reps', 'cool_max_s', 'rows'):
                opts[key] = float(value) if key == 'cool_max_s' else int(value)
            else:
                raise SystemExit(f'unknown option {a}')
        else:
            positional.append(a)
    return positional, opts


def main():
    if subprocess.check_output(['hostname'], text=True).strip() != 'llm-test-128':
        raise SystemExit('Unexpected host')
    positional, opts = parse_args(sys.argv[1:])
    if opts.get('count_tokens'):
        if len(positional) != 1:
            raise SystemExit(__doc__)
        count_tokens(Path(positional[0]).resolve(), opts['rows'])
        return
    if len(positional) != 2:
        raise SystemExit(__doc__)
    out, modes = Path(positional[0]).resolve(), positional[1].split(',')
    bad = [m for m in modes if m not in rm.SLOTS]
    if bad:
        raise SystemExit(f'unknown modes {bad}')
    known = {t.id for t in qt.build_tasks()}
    bad = [t for t in opts['tasks'] if t not in known]
    if bad:
        raise SystemExit(f'unknown tasks {bad}')
    if opts['reps'] < 1 or opts['cool_max_s'] <= 0:
        raise SystemExit('bad reps / cool-max-s')
    tasks = [t for t in qt.build_tasks() if t.id in opts['tasks']]
    rm.PREFIX, rm.OUT = UNIT_PREFIX, out                          # юниты набора не пересекаются с юнитами baseline
    rm.LIMIT.update(opts['pl'])
    out.mkdir(parents=True, exist_ok=False)
    lock = open('/ct128-lab-20261203/gpu.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    legacy = Path('/root/ab-20261124/autotune-ct128.lock')
    if legacy.exists():                                          # как в run_matrix.py: не пересекаться со старым стендом
        legacy_lock = legacy.open('a')
        for _ in range(60):
            try:
                fcntl.flock(legacy_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(1)
        else:
            raise SystemExit('legacy lab lock is held by another process')
    for unit_name in ('SIGTERM', 'SIGHUP'):
        signal.signal(getattr(signal, unit_name),
                      lambda signum, frame: (_ for _ in ()).throw(KeyboardInterrupt(f'signal {signum}')))
    rm.pick_feature()
    manifest = qt.quality_manifest()
    manifest['prompt_tokens'] = None                              # заполняется фактами запросов (usage)
    rm.write_json(out / 'manifest.json', manifest)
    summary = {'run_dir': out.name, 'started': datetime.now().astimezone().isoformat(),
               'harness_sha256': {name: file_sha(Path(__file__).resolve().parent / name)
                                  for name in ('run_quality.py', 'quality_tasks.py', 'run_matrix.py')},
               'feature_fields': rm.FEATURE, 'sensors_unavailable': sorted(set(rm.SENSORS_UNAVAILABLE)),
               'options': opts, 'power_limit_expected': dict(rm.LIMIT), 'manifest': manifest, 'modes': [],
               'complete': False}
    for mode in modes:
        print(f'MODE {mode} start {datetime.now().astimezone().isoformat()}', flush=True)
        try:
            session = run_session(mode, opts, tasks)
        except KeyboardInterrupt:
            summary['interrupted'] = True
            print('INTERRUPTED by signal', flush=True)
            break
        except Exception as exc:
            session = {'mode': mode, 'error': repr(exc)}
            print(f'MODE_ERROR {mode} {exc!r}', flush=True)
        summary['modes'].append(session)
        if session.get('interrupted'):
            summary['interrupted'] = True
        rm.write_json(out / 'summary.json', summary)
        if session.get('error'):
            go_on, text = rm.next_after_error(session)
            print(text, flush=True)
            if not go_on:
                break
    summary['finished'] = datetime.now().astimezone().isoformat()
    summary['complete'] = not summary.get('interrupted') and all(not m.get('error') for m in summary['modes'])
    rm.write_json(out / 'summary.json', summary)
    print('COMPLETE modes=' + ','.join(m['mode'] for m in summary['modes']), flush=True)


if __name__ == '__main__':
    main()
