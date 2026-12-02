"""Collect actual local machine and Ollama evidence; missing entries remain null."""
import argparse,platform,sys,sqlite3,os,json,subprocess,shutil,urllib.request,importlib.metadata,re
from datetime import datetime,timezone
from pathlib import Path

def command(args):
    if not shutil.which(args[0]):return None
    try:return subprocess.check_output(args,stderr=subprocess.STDOUT,text=True,timeout=10).strip()
    except (OSError,subprocess.SubprocessError):return None

def api(path,base):
    try:
        with urllib.request.urlopen(base+path,timeout=5) as r:return json.load(r)
    except (OSError,ValueError):return None

def collect(base='http://127.0.0.1:11434',model='qwen2.5:7b'):
    memory=None;cpu=platform.processor() or None
    if platform.system()=='Linux':
        if Path('/proc/meminfo').exists():
            m=re.search(r'MemTotal:\s+(\d+)',Path('/proc/meminfo').read_text());memory=int(m.group(1))*1024 if m else None
        if Path('/proc/cpuinfo').exists():
            m=re.search(r'^model name\s*:\s*(.+)',Path('/proc/cpuinfo').read_text(),re.M);cpu=m.group(1) if m else cpu
    elif platform.system()=='Darwin':
        a=command(['sysctl','-n','hw.memsize']);memory=int(a) if a and a.isdigit() else None;cpu=command(['sysctl','-n','machdep.cpu.brand_string']) or cpu
    elif platform.system()=='Windows':
        a=command(['powershell','-NoProfile','-Command','(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory']);memory=int(a) if a and a.isdigit() else None;cpu=command(['powershell','-NoProfile','-Command','(Get-CimInstance Win32_Processor).Name']) or cpu
    gpu=command(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'])
    if not gpu and platform.system()=='Darwin':gpu=command(['system_profiler','SPDisplaysDataType'])
    if not gpu and platform.system()=='Windows':gpu=command(['powershell','-NoProfile','-Command','Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json'])
    tags=api('/api/tags',base);active=api('/api/ps',base)
    return dict(collected_at=datetime.now(timezone.utc).isoformat(),os=platform.platform(),cpu=cpu,logical_cpus_visible=os.cpu_count(),ram_bytes_visible=memory,gpu_report=gpu,python=platform.python_version(),sqlite=sqlite3.sqlite_version,jsonschema=importlib.metadata.version('jsonschema'),ollama_version=api('/api/version',base),configured_model=model,installed_models=tags,loaded_models=active,notes='null = non rilevato; la RAM visibile in un container non è la RAM del PC di Eduardo. Verificare GPU/VRAM manualmente se non rilevata.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:11434');p.add_argument('--model',default='qwen2.5:7b');p.add_argument('--out',default='evidence/environment.json');a=p.parse_args();d=collect(a.url,a.model);Path(a.out).parent.mkdir(parents=True,exist_ok=True);Path(a.out).write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(d,indent=2,ensure_ascii=False))
