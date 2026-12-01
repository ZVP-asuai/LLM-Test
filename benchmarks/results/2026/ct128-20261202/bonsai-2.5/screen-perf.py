#!/usr/bin/env python3
import os,sys,time,json,subprocess,threading,urllib.request,pathlib,statistics,signal
D=pathlib.Path(__file__).resolve().parent
os.chdir(D)
assert subprocess.check_output(['hostname'],text=True).strip()=='llm-test-128'
binary=pathlib.Path(sys.argv[1]).resolve() if len(sys.argv)>1 else next(D.glob('runtime/**/llama-server'))
assert (D/'model.gguf').is_file()
env=os.environ.copy()
env['LD_LIBRARY_PATH']=str(binary.parent)+':'+str(binary.parent.parent/'lib')+':/opt/nvidia-host:'+env.get('LD_LIBRARY_PATH','')
env['CUDA_VISIBLE_DEVICES']='0'
BASE_ENV=env.copy()
port=18829
base='http://127.0.0.1:'+str(port)
def api(path,payload=None,timeout=300):
    req=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
def run(name,ctx,kv,mtp,pmin,ub):
    args=[str(binary),'-m',str(D/'model.gguf'),'-ngl','99','-fa','on','-c',str(ctx),'-np','1','-b','2048','-ub',str(ub),'-ctk',kv,'-ctv',kv,'--fit','off','--host','127.0.0.1','--port',str(port),'--cache-ram','0']
    if mtp: args+=['--spec-type','draft-mtp','--spec-draft-n-min','0','--spec-draft-n-max',str(mtp),'--spec-draft-p-min',str(pmin)]
    else: args+=['--spec-type','none']
    env.clear(); env.update(BASE_ENV); env.update(FLAGS[name]); print(name,args,FLAGS[name],flush=True)
    with open(name+'.log','w') as log:
        proc=subprocess.Popen(args,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        stop=threading.Event(); samples=[]; alarms=[]
        def monitor():
            while not stop.is_set():
                try:
                    line=subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu,memory.used,power.draw,utilization.gpu','--format=csv,noheader,nounits'],text=True,timeout=4).strip()
                    s=[float(x.strip()) for x in line.split(',')]; samples.append([time.time(),*s])
                    if s[0]>=70: alarms.append(s); os.killpg(proc.pid,signal.SIGTERM); break
                except Exception as e: print('monitor',e,flush=True); alarms.append(str(e)); proc.terminate(); break
                stop.wait(0.5)
        t=threading.Thread(target=monitor,daemon=True); t.start()
        result={'name':name,'args':args,'ctx':ctx}
        try:
            for i in range(120):
                if proc.poll() is not None: raise RuntimeError('server exited '+str(proc.returncode))
                try:
                    if api('/health',timeout=2).get('status')=='ok': break
                except Exception: pass
                time.sleep(0.5)
            else: raise RuntimeError('startup timeout')
            result['props']=api('/props')
            # warm up without measuring
            api('/completion',{'prompt':'The capital of France is','n_predict':8,'temperature':0,'cache_prompt':False})
            prompts=[('code','Write a complete Python module with a thread-safe LRU cache, type annotations, docstrings, tests, and an explanation of time complexity. Provide at least 500 tokens.'),
            ('ru','Напиши подробно на русском языке алгоритм диагностики промышленной сети Modbus TCP, с примером Python и описанием обработки ошибок.')]
            if ctx>=262144: prompts.append(('long',('Record: the controller polls industrial sensors and validates timestamps.\n'*2700)+'\nSecret test code is LAB-814739. Repeat the exact secret test code and nothing else.'))
            if ctx<262144: prompts.append(('long',('Record: the controller polls industrial sensors and validates timestamps.\n'*2700)+'\nSecret test code is LAB-814739. Repeat the exact secret test code and nothing else.'))
            tests=[]
            for tag,prompt in prompts:
                prompt=api('/apply-template',{'messages':[{'role':'user','content':prompt}],'chat_template_kwargs':{'enable_thinking':False}})['prompt']
                start=time.monotonic(); payload={'prompt':prompt,'n_predict':512 if tag!='long' else 32,'temperature':0,'seed':42,'cache_prompt':False,'stream':True}
                req=urllib.request.Request(base+'/completion',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
                first=None; last={}; pieces=[]
                with urllib.request.urlopen(req,timeout=300) as r:
                    for raw in r:
                        if not raw.startswith(b'data: '): continue
                        x=raw[6:].strip()
                        if x==b'[DONE]': continue
                        j=json.loads(x); last=j
                        if j.get('content'):
                            if first is None: first=time.monotonic()-start
                            pieces.append(j['content'])
                rec={'tag':tag,'ttft_s':first,'wall_s':time.monotonic()-start,'timings':last.get('timings'),'text':''.join(pieces),'final':last}
                tests.append(rec)
                print(name,tag,'TTFT',first,'timings',rec['timings'],flush=True)
            result['tests']=tests
        except Exception as e: result['error']=str(e); print(name,'ERROR',e,flush=True)
        finally:
            stop.set(); t.join(timeout=5)
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=10)
                except subprocess.TimeoutExpired: proc.kill();proc.wait()
            result['samples']=samples; result['alarms']=alarms
            (D/(name+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2))
            if samples: print(name,'peak temp',max(s[1] for s in samples),'VRAM',max(s[2] for s in samples),'power',max(s[3] for s in samples),flush=True)
            if alarms: raise RuntimeError('Temperature/telemetry guard triggered')
    return result

FLAGS={'perf-stock':{},'perf-lean':{'LLAMA_MTP_PREFILL_LEAN':'1'},'perf-cuda':{'GGML_CUDA_PREFILL_OPT':'1'},'perf-both':{'LLAMA_MTP_PREFILL_LEAN':'1','GGML_CUDA_PREFILL_OPT':'1'}}
for name in FLAGS: run(name,262144,'q8_0',2,0.1,512)
