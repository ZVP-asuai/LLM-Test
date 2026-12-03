
import concurrent.futures
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

LAB = Path('/var/lib/strata-data/ct128-lab-20261130')
QWEN = LAB / 'qwen-256k'
CONFIG = QWEN / 'final-qualified-20261130/config-tested.json'
FIXTURES = QWEN / 'integration-qualification/heldout'
CONTROL = LAB / 'engines/strata-control-0.1.70-linux-x86_64'
TOKENIZER = '/var/lib/strata-data/packs/unsloth-ud-q4_k_xl-ablm06/tokenizer'
HASH = 'b8f63e4dabc4b7e9266cbfb09d9f744da10722f636c03b4fdde8cbd8f059d2f2'
UUID = {
    1: 'GPU-c09aac19-fd84-407a-8c4c-064b2b6eb6f2',
    5: 'GPU-aa42097d-2b47-ab10-22a4-dd204c234933',
    6: 'GPU-367a0837-21e4-64b8-d522-5cc3cf7297b2',
}
PORT = {'3090':18131,'3080':18135,'pair':18156}
SLOTS = {'3090':(1,), '3080':(5,), 'pair':(5,6)}
GROUPS = {'parallel':(('3090','3080'),), 'pair':(('pair',),), 'single3090':(('3090',),), 'single3080':(('3080',),)}
LIMIT = {1:300,5:290,6:290}
CASES = ('32k','128k','253k')
FEATURE = 'index,uuid,pci.bus_id,temperature.gpu,temperature.memory,memory.used,memory.total,power.draw,power.limit,utilization.gpu,pcie.link.gen.current,pcie.link.width.current'
OUT = Path(sys.argv[1])
MODE = sys.argv[2]
PREFIX = 'ct128-qwen-gpu-matrix'
if not OUT.is_dir() or subprocess.check_output(['hostname'],text=True).strip()!='llm-test-128':
    raise SystemExit('Unexpected host or output folder')
if not FIXTURES.is_dir():
    raise SystemExit('Bench fixtures not present')

def handle_signal(signum, frame):
    raise KeyboardInterrupt(f'signal {signum}')
signal.signal(signal.SIGTERM, handle_signal)
signal.signal(signal.SIGHUP, handle_signal)

def command(*args, timeout=7):
    return subprocess.check_output(args, timeout=timeout, text=True)
def gpu_sample(timeout=4):
    raw=command('nvidia-smi','--query-gpu='+FEATURE,'--format=csv,noheader,nounits',timeout=timeout)
    return {r[1].strip():[v.strip() for v in r] for r in csv.reader(io.StringIO(raw))}
def accessible_ram_mib():
    line=next(l for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))
    return int(line.split()[1])//1024
def unit(mode):
    return PREFIX+'-'+mode
def fetch(port, path, timeout=7):
    with urllib.request.urlopen(f'http://127.0.0.1:{port}'+path,timeout=timeout) as response:
        return json.load(response)
def record(path,row):
    with path.open('a') as file:
        file.write(json.dumps(row,ensure_ascii=False)+'\n')
def make_profile(mode, sample):
    cfg=json.loads(CONFIG.read_text())
    path=Path(cfg['exe'])
    if hashlib.file_digest(path.open('rb'),'sha256').hexdigest()!=HASH:
        raise RuntimeError('Frozen Strata binary SHA mismatch')
    directory=OUT/mode
    directory.mkdir()
    shutil.chown(directory,user='strata',group='strata')
    directory.chmod(0o750)
    indices=[int(sample[UUID[s]][0]) for s in SLOTS[mode]]
    # UUIDs explicitly constrain the CUDA child. Control sees the real container ordinals
    # for its telemetry and for choosing the GPU layer split.
    cfg.update(gpu=indices if len(indices)>1 else indices[0], log=str(directory/'engine.log'),
               host='127.0.0.1',port=PORT[mode],parallel=1,no_key=True,gpu_order='as_given')
    cfg['env']['CUDA_VISIBLE_DEVICES']=','.join(UUID[s] for s in SLOTS[mode])
    cfg['env']['CUDA_DEVICE_ORDER']='PCI_BUS_ID'
    if mode=='pair':
        cfg['layer_split']='auto'
    path=directory/'config.json'
    path.write_text(json.dumps(cfg,ensure_ascii=False,indent=2))
    shutil.chown(path,user='strata',group='strata')
    path.chmod(0o640)
    return directory,path

def server_start(mode, directory, config):
    call=['systemd-run','--unit='+unit(mode),'--collect',
          '-p','User=strata','-p','Group=strata','-p','LimitMEMLOCK=infinity',
          '-p','RuntimeMaxSec=850','-p','TimeoutStopSec=6',
          '-p','WorkingDirectory='+str(CONTROL),
          '-p','StandardOutput=append:'+str(directory/'server.log'),
          '-p','StandardError=append:'+str(directory/'server.log'),
          '-E','HOME=/opt/strata-0221','-E','CUDA_DEVICE_ORDER=PCI_BUS_ID',
          str(CONTROL/'python/bin/python3.12'),'-m','serve.server','--engine','strata',
          '--config',str(config),'--tokenizer',TOKENIZER,'--host','127.0.0.1','--port',str(PORT[mode]),
          '--parallel','1','--lazy','--offline','--no-fit-max-tokens']
    subprocess.run(call,check=True,timeout=12)

def ask(mode, name, prompt, cap, thinking):
    payload=dict(messages=[dict(role='user',content=prompt)],max_tokens=cap,
                 temperature=0,stream=True,stream_options={'include_usage':True},
                 chat_template_kwargs={'enable_thinking':thinking,'reasoning_effort':'xhigh' if thinking else 'none'})
    url=f'http://127.0.0.1:{PORT[mode]}/v1/chat/completions'
    req=urllib.request.Request(url,json.dumps(payload).encode(),{'Content-Type':'application/json'})
    started=time.monotonic()
    first=visible=None
    usage={}
    finish=None
    text=''
    done=False
    hidden=0
    with urllib.request.urlopen(req,timeout=285) as response:
        for line in response:
            if line.strip()==b'data: [DONE]':
                done=True
                break
            if not line.startswith(b'data: '):
                continue
            item=json.loads(line[6:])
            if item.get('error'):
                raise RuntimeError(str(item['error']))
            usage=item.get('usage') or usage
            for choice in item.get('choices',[]):
                delta=choice.get('delta',{})
                thought=delta.get('reasoning') or delta.get('reasoning_content') or ''
                content=delta.get('content') or ''
                if first is None and (thought or content):
                    first=time.monotonic()
                if visible is None and content:
                    visible=time.monotonic()
                hidden+=len(thought)
                text+=content
                finish=choice.get('finish_reason') or finish
    if not done or not finish or not usage:
        raise RuntimeError(f'{mode}/{name}: incomplete API stream')
    elapsed=time.monotonic()-started
    timing=fetch(PORT[mode],'/v1/status').get('last_timings',{})
    row=dict(mode=mode,case=name,usage=usage,finish=finish,ttft=round(first-started,3) if first else None,
             visible_s=round(visible-started,3) if visible else None,total_s=round(elapsed,3),reasoning_chars=hidden,
             timings=timing,answer_sha256=hashlib.sha256(text.encode()).hexdigest())
    return row,text

def run_client(mode, directory):
    port=PORT[mode]
    for _ in range(40):
        try:
            fetch(port,'/v1/models',2)
            break
        except (OSError,ValueError):
            time.sleep(.5)
    else:
        raise RuntimeError(f'{mode}: no model API')
    print(f'{mode} loading',flush=True)
    warmed,reply=ask(mode,'warmup','Reply exactly PONG.',32,False)
    record(directory/'measure.jsonl',warmed)
    if 'PONG' not in reply.upper():
        raise RuntimeError(f'{mode}: warmup incorrect')
    health=fetch(port,'/health')
    (directory/'health-after-load.json').write_text(json.dumps(health,ensure_ascii=False,indent=2))
    print(f'{mode} ready context={health.get("max_context")}',flush=True)
    for name in CASES:
        expected=json.loads((FIXTURES/f'expected-{name}.json').read_text())
        prompt=(FIXTURES/f'prompt-{name}.txt').read_text()
        row,reply=ask(mode,name,prompt,2048,True)
        actual=None
        try:
            actual=json.loads(reply.strip())
        except ValueError:
            match=re.search(r'\{.*\}',reply,re.S)
            if match:
                try:
                    actual=json.loads(match.group())
                except ValueError:
                    pass
        inp=row['usage'].get('prompt_tokens',0)
        row['pass']=bool(row['finish']=='stop' and actual==expected and inp and inp+2048<=262144 and row['reasoning_chars']>0)
        row['prompt_sha256']=hashlib.sha256(prompt.encode()).hexdigest()
        record(directory/'measure.jsonl',row)
        print('RESULT '+json.dumps(row,ensure_ascii=False),flush=True)
    return True

def guard(group, sample, started):
    if set(sample)!=set(UUID.values()):
        raise RuntimeError('GPU missing or slot 7 unexpectedly visible')
    if accessible_ram_mib()<10240:
        raise RuntimeError('Less than 10 GiB available memory in CT128')
    for mode in group:
        for slot in SLOTS[mode]:
            row=sample[UUID[slot]]
            core=float(row[3])
            mem=float(row[4]) if row[4] not in ('N/A','[N/A]','[Not Supported]') else None
            if core>=70 or (mem is not None and mem>=70) or float(row[8])!=LIMIT[slot]:
                raise RuntimeError(f'Slot {slot} guard: core {row[3]}, memory {row[4]}, limit {row[8]}')
            record(OUT/mode/'telemetry.jsonl',{'t':round(time.monotonic()-started,2),'slot':slot,'v':row})

def verify_assignments(group, completed):
    rows=command('nvidia-smi','--query-compute-apps=gpu_uuid,pid,process_name,used_gpu_memory','--format=csv,noheader,nounits').splitlines()
    for raw in csv.reader(rows):
        if len(raw)<4 or 'strata' not in raw[2].lower():
            continue
        uuid,pid=raw[0].strip(),raw[1].strip()
        try:
            location=Path('/proc',pid,'cgroup').read_text()
        except OSError:
            continue
        for mode in group:
            if unit(mode)+'.service' in location and uuid not in {UUID[s] for s in SLOTS[mode]}:
                raise RuntimeError(f'{mode} used an unexpected GPU (pid {pid})')

def run_group(group):
    for attempt in range(4):
        try:
            initial=gpu_sample(timeout=10)
            break
        except subprocess.TimeoutExpired:
            if attempt==3:
                raise
            time.sleep(4)
    if set(initial)!=set(UUID.values()):
        raise RuntimeError('Unexpected GPU assignment before start')
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=len(group))
    submitted={}
    active=set()
    try:
        for mode in group:
            directory,path=make_profile(mode,initial)
            active.add(mode)
            server_start(mode,directory,path)
        started=time.monotonic()
        submitted={mode:pool.submit(run_client,mode,OUT/mode) for mode in group}
        last=0
        while not all(f.done() for f in submitted.values()):
            sample=gpu_sample()
            guard(tuple(active),sample,started)
            verify_assignments(group,submitted)
            elapsed=time.monotonic()-started
            for mode,future in submitted.items():
                if future.done() and mode in active:
                    future.result()
                    subprocess.run(['systemctl','stop',unit(mode)],timeout=14,check=True)
                    active.remove(mode)
            if elapsed-last>=20:
                print(f'T+{int(elapsed)}s ram_available={accessible_ram_mib()}MiB '+
                      ' '.join(f'SLOT{s} {sample[UUID[s]][3]}C/{sample[UUID[s]][5]}MiB/{sample[UUID[s]][7]}W' for s in UUID),flush=True)
                last=elapsed
            if elapsed>820:
                raise RuntimeError('Overall group timeout')
            time.sleep(1)
        for future in submitted.values():
            future.result()
    finally:
        if active:
            subprocess.run(['systemctl','stop','--no-block',*(unit(mode) for mode in sorted(active))],
                           timeout=12,check=False)
        pool.shutdown(wait=True,cancel_futures=True)

for group in GROUPS[MODE]:
    run_group(group)
print('COMPLETE '+MODE,flush=True)

