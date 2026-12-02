#!/usr/bin/env python3
import os,sys,time,json,subprocess,threading,urllib.request,urllib.error,pathlib,statistics,signal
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
def generate(prompt,n,cache=False):
    start=time.monotonic(); payload={'prompt':prompt,'n_predict':n,'temperature':0,'seed':42,'cache_prompt':cache,'stream':True}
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
def run(name,mtp,chunk,extra=(),full=False):
    s=gpu()
    if s[0]>=70 or s[1]>=256: raise RuntimeError('GPU busy or hot: '+str(s))
    args=[str(binary),str(model),'--model-id','bonsai2.5-27b','--max-context','262144','--kv-capacity','262144','--kv-dtype','rk8v4','--gdn-state-fp16','--max-concurrency','1','--prefill-chunk',str(chunk),'--host','127.0.0.1','--port','18830','--spec','mtp' if mtp else 'none']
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
            prompts=[('code','Write a complete Python module with a thread-safe LRU cache, type annotations, docstrings, tests, and an explanation of time complexity. Provide at least 500 tokens.'),('ru','Напиши подробно на русском языке алгоритм диагностики промышленной сети Modbus TCP, с примером Python и описанием обработки ошибок.'),('long',('Record: the controller polls industrial sensors and validates timestamps.\n'*2700)+'\nSecret test code is LAB-814739. Repeat the exact secret test code and nothing else.')]
            tests=[]
            for tag,prompt in prompts:
                rec=generate(render(prompt),512 if tag!='long' else 32)
                rec['tag']=tag; tests.append(rec)
                print(name,tag,'TTFT',rec['ttft_s'],'timings',rec['timings'],'output' if tag=='long' else '',rec['text'] if tag=='long' else '',flush=True)
            result['tests']=tests
            # Same synthetic coding/tool task for each backend. Never execute tool calls.
            tools=[{'type':'function','function':{'name':'read_registers','description':'Read holding registers in a synthetic Modbus simulator.','parameters':{'type':'object','properties':{'unit_id':{'type':'integer'},'address':{'type':'integer'},'count':{'type':'integer'}},'required':['unit_id','address','count'],'additionalProperties':False}}}]
            for i,question in enumerate(['Call read_registers exactly once for unit 7, address 100, count 12. Do not invent values.','Вызови read_registers для устройства 11, адреса 401, количества 8. Не выдумывай результаты.']):
                resp=api('/v1/chat/completions',{'model':'bonsai2.5-27b','messages':[{'role':'user','content':question}],'tools':tools,'tool_choice':'auto','temperature':0,'seed':42,'max_tokens':1024,'reasoning_effort':'xhigh'},timeout=120)
                msg=resp['choices'][0]['message']; calls=msg.get('tool_calls') or []; expected=[{'unit_id':7,'address':100,'count':12},{'unit_id':11,'address':401,'count':8}][i]
                try: passed=len(calls)==1 and calls[0]['function']['name']=='read_registers' and json.loads(calls[0]['function']['arguments'])==expected
                except Exception: passed=False
                print(name,'tool',i,'pass',passed,'timings',resp.get('timings'),'calls',calls,flush=True)
                tests.append({'tag':'tool-'+str(i),'pass':passed,'response':resp})
            if full:
                for tag,question,expected in [('xhigh-code','Write only a Python expression (no markdown) that returns the sum of squares of integers from 1 to 10.','385'),('xhigh-reason','A controller polls 12 sensors every 250 ms, each response contains 40 bytes. Ignoring overhead, how many bytes arrive in 15 seconds? Return the integer only.','28800')]:
                    resp=api('/v1/chat/completions',{'model':'bonsai2.5-27b','messages':[{'role':'user','content':question}],'temperature':0,'max_tokens':1024,'chat_template_kwargs':{'enable_thinking':True,'reasoning_effort':'xhigh'}},timeout=120)
                    msg=resp['choices'][0]['message']; print(tag,repr(msg.get('content')),'reasoning chars',len(msg.get('reasoning_content') or ''),'finish',resp['choices'][0].get('finish_reason'),flush=True)
                    tests.append({'tag':tag,'response':resp,'expected':expected})
                def toks(text): return api('/tokenize',{'content':text,'add_special':False})['tokens']
                prefix,suffix=render('PLACEHOLDERXYZ').split('PLACEHOLDERXYZ')
                prefix=toks(prefix+'Read this archive and extract the three access-free test identifiers.\n')
                suffix=toks('\nReturn only the three identifiers in order of appearance, separated by commas. Do not invent identifiers.'+suffix)
                filler=toks('Record: the controller polls industrial sensors, validates timestamps, and records the measured values. The engineer reviews the quality flags and the operational log.\n')
                markers=[toks('\nArchive marker 1: TEST-ALPHA-81739.\n'),toks('\nArchive marker 2: TEST-BRAVO-62481.\n'),toks('\nArchive marker 3: TEST-CHARLIE-95327.\n')]
                def pad(n): return (filler*((n+len(filler)-1)//len(filler)))[:n]
                tokens=prefix[:]
                for pos,mark in zip([26000,130000,234000],markers): tokens+=pad(pos-len(tokens))+mark
                tokens+=pad(260000-len(tokens)-len(suffix))+suffix
                assert len(tokens)==260000
                print('FULL INPUT',len(tokens),flush=True)
                rec=generate(tokens,64,True); rec['tag']='full260k'; tests.append(rec)
                print('FULL RESULT',rec['text'],rec['timings'],flush=True)
                warm=generate(tokens,64,True); warm['tag']='warm260k'; tests.append(warm)
                print('WARM RESULT',warm['text'],warm['timings'],'ttft',warm['ttft_s'],flush=True)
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
arms={'p3-full-q8-adaptive7':(7,1024,('dspine-q8','--adaptive-mtp'),True),'p3-full-q8-11':(11,1024,('dspine-q8',),True),'p3-full-q4mid-11':(11,1024,('dspine-q4mid',),True),'p3-full-q4mid-adaptive7':(7,1024,('dspine-q4mid','--adaptive-mtp'),True)}
for name in sys.argv[1:]:
    r=run(name,*arms[name])
