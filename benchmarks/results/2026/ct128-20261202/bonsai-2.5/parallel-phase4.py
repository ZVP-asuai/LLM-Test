#!/usr/bin/env python3
import os,sys,time,json,subprocess,threading,urllib.request,urllib.error,pathlib,statistics,signal,concurrent.futures
D=pathlib.Path(__file__).resolve().parent
os.chdir(D)
assert subprocess.check_output(['hostname'],text=True).strip()=='llm-test-128'
binary=next((D/'ninfer'/'runtime').rglob('ninfer-serve'))
model=next((D/'ninfer').glob('*.ninfer'))
env=os.environ.copy()
libs=sorted(set(str(f.parent) for f in (D/'ninfer'/'runtime').rglob('*.so*') if f.is_file()))
env['LD_LIBRARY_PATH']=':'.join([str(binary.parent),'/opt/nvidia-host',*libs,env.get('LD_LIBRARY_PATH','')])
env['CUDA_VISIBLE_DEVICES']='0'
env['HOME']=str(D/'ninfer'/'home')
pathlib.Path(env['HOME']).mkdir(exist_ok=True)
base='http://127.0.0.1:18830'
def api(path,payload=None,timeout=300):
    req=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'{path} HTTP {e.code}: '+e.read().decode()[:2000])
def gpu():
    line=subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu,memory.used,power.draw,utilization.gpu','--format=csv,noheader,nounits'],text=True,timeout=5).strip()
    return [float(x.strip()) for x in line.split(',')]
def generate(prompt,n):
    start=time.monotonic(); payload={'prompt':prompt,'n_predict':n,'temperature':0,'seed':42,'cache_prompt':False,'stream':True}
    req=urllib.request.Request(base+'/completion',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    first=None; last={}; pieces=[]
    with urllib.request.urlopen(req,timeout=900) as r:
        for raw in r:
            if not raw.startswith(b'data: '): continue
            x=raw[6:].strip()
            if x==b'[DONE]': continue
            j=json.loads(x); last=j
            if j.get('error'): raise RuntimeError(str(j))
            if j.get('content'):
                if first is None: first=time.monotonic()-start
                pieces.append(j['content'])
    return {'ttft_s':first,'wall_s':time.monotonic()-start,'timings':last.get('timings'),'text':''.join(pieces),'final':last}
def run(name,mtp,chunk,extra=(),lanes=1):
    s=gpu()
    if s[0]>=70 or s[1]>=256: raise RuntimeError('GPU busy or hot: '+str(s))
    args=[str(binary),str(model),'--model-id','bonsai2.5-27b','--max-context','262144','--kv-capacity','262144','--kv-dtype','rk8v4','--gdn-state-fp16','--max-concurrency',str(lanes),'--prefill-chunk',str(chunk),'--host','127.0.0.1','--port','18830','--spec','mtp' if mtp else 'none']
    if mtp: args+=['--draft-tokens',str(mtp)]
    extra=list(extra)
    for variant in ('dspine','dspine-q4mid','dspine-q8'):
        if variant in extra:
            files={'dspine':'Qwen3.8-27B-DSpine-b16-ninfer-v3.ninfer','dspine-q4mid':'Bonsai-2.5-27B-DSpine-r2-q4mid-ninfer-v3.ninfer','dspine-q8':'Bonsai-2.5-27B-DSpine-r2-q8-ninfer-v3.ninfer'}
            args[args.index('--spec')+1]='dspine'; extra.remove(variant); args+=['--draft-model',str(D/'ninfer'/'draft'/files[variant])]
    if 'fp32' in extra: args.remove('--gdn-state-fp16'); extra.remove('fp32')
    if 'int8' in extra: args[args.index('--kv-dtype')+1]='int8'; extra.remove('int8')
    if 'bf16p' in extra: args[args.index('--kv-dtype')+1]='bf16p'; extra.remove('bf16p')
    args+=extra
    print(name,args,flush=True)
    with open(name+'.log','w') as log:
        proc=subprocess.Popen(args,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        stop=threading.Event(); samples=[]; alarms=[]
        def monitor():
            while not stop.is_set():
                try:
                    s=gpu(); samples.append([time.time(),*s])
                    if s[0]>=70: alarms.append(s); os.killpg(proc.pid,signal.SIGTERM); break
                except Exception as e:
                    alarms.append(str(e)); proc.terminate(); break
                stop.wait(0.5)
        t=threading.Thread(target=monitor,daemon=True); t.start()
        result={'name':name,'args':args}
        try:
            for i in range(240):
                if proc.poll() is not None: raise RuntimeError('server exited '+str(proc.returncode))
                try:
                    result['props']=api('/props',timeout=2); break
                except Exception: pass
                time.sleep(0.5)
            else: raise RuntimeError('startup timeout')
            def render(text):
                return api('/apply-template',{'messages':[{'role':'user','content':text}],'chat_template_kwargs':{'enable_thinking':False}})['prompt']
            generate(render('Write the number 7.'),8)
            tests=[]
            for round_id in range(2):
                inputs=[render('Write a complete Python module with type annotations and tests implementing a thread-safe LRU cache for task '+str(i)+'. Provide at least 1000 tokens.') if i%2==0 else render('Напиши подробное руководство по диагностике промышленной сети Modbus TCP, с примерами Python, вариант '+str(i)+'.') for i in range(lanes)]
                gate=threading.Barrier(lanes)
                def work(p):
                    gate.wait(); return generate(p,1024)
                start=time.monotonic()
                with concurrent.futures.ThreadPoolExecutor(max_workers=lanes) as pool: recs=list(pool.map(work,inputs))
                wall=time.monotonic()-start
                total=sum(x['timings']['predicted_n'] for x in recs)
                tests.append({'round':round_id,'wall_s':wall,'aggregate_tps':total/wall,'requests':recs})
                print(name,'round',round_id,'aggregate',round(total/wall,2),'tokens',total,'individual',[round(x['timings']['predicted_per_second'],2) for x in recs],'TTFT',[round(x['ttft_s'],3) for x in recs],flush=True)
            result['tests']=tests
            # Distinct 8K needles, same admission and concurrent width.
            inputs=[render(('Record: the controller polls industrial sensors and validates timestamps.\n'*680)+'\nSecret test code is LAB-'+str(814739+i)+'. Repeat the exact secret test code and nothing else.') for i in range(lanes)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=lanes) as pool: retrieval=list(pool.map(lambda p:generate(p,32),inputs))
            result['retrieval']=retrieval
            correct=[x['text'].strip()=='LAB-'+str(814739+i) for i,x in enumerate(retrieval)]
            print(name,'retrieval',correct,flush=True)
        except Exception as e:
            result['error']=str(e); print(name,'ERROR',e,flush=True)
        finally:
            stop.set();t.join(timeout=5)
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=15)
                except subprocess.TimeoutExpired: proc.kill();proc.wait()
            result['samples']=samples;result['alarms']=alarms
            (D/(name+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2))
            if samples: print(name,'peak temp',max(s[1] for s in samples),'VRAM',max(s[2] for s in samples),'power',max(s[3] for s in samples),flush=True)
            if alarms: raise RuntimeError('Temperature/telemetry guard triggered')
    return result
q8=('dspine-q8','--adaptive-mtp')
arms={f'p4-par-{b}-{n}':(7 if b=='dspine' else 3,1024,q8 if b=='dspine' else (),n) for b in ('mtp','dspine') for n in (1,2,4,8)}
for name in sys.argv[1:]:
    r=run(name,*arms[name])
