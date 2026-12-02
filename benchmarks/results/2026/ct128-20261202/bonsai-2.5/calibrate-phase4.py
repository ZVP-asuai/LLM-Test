#!/usr/bin/env python3
import os,subprocess,pathlib,time,json,signal
D=pathlib.Path(__file__).resolve().parent
assert subprocess.check_output(['hostname'],text=True).strip()=='llm-test-128'
B=next((D/'ninfer'/'runtime').rglob('ninfer-calibrate'))
e=os.environ.copy(); e['LD_LIBRARY_PATH']=str(B.parent)+':/opt/nvidia-host'; e['CUDA_VISIBLE_DEVICES']='0'; e['HOME']=str(D/'ninfer'/'home')
def gpu():return [float(v) for v in subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu,memory.used,power.draw,power.limit','--format=csv,noheader,nounits'],text=True,timeout=5).strip().split(',')]
assert gpu()[1]<256 and gpu()[0]<70 and gpu()[3]==300
samples=[]
for prefix in ['t2_i8','attn_prompt','gdn_two_stage']:
 print('CALIBRATE',prefix,flush=True)
 with open(D/('cal4-'+prefix+'.log'),'w') as f:
  p=subprocess.Popen([str(B),'--device','0','--only',prefix,'--out',str(D/'phase4-local-profile.json'),'--repeat','7','--detail'],env=e,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
  try:
   while p.poll() is None:
    s=gpu();samples.append([time.time(),prefix,*s])
    if s[0]>=70 or s[3]!=300:raise RuntimeError('GPU guard: '+str(s))
    time.sleep(.5)
   print('EXIT',prefix,p.returncode,flush=True)
   if p.returncode:raise RuntimeError('calibration failed')
  finally:
   if p.poll() is None:
    os.killpg(p.pid,signal.SIGTERM)
    try:p.wait(timeout=10)
    except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
   (D/'phase4-calibration-samples.json').write_text(json.dumps(samples))
print('DONE peak',max(s[2] for s in samples),flush=True)
