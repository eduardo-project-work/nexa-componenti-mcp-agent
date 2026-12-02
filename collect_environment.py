"""Rilevazione dell'ambiente reale: hardware, software e stato di Ollama.

Raccoglie SOLO campi tecnici pertinenti tramite elenchi di inclusione: niente numero di serie,
UUID, hostname, nome utente, indirizzi di rete o percorsi personali. I valori non rilevati
restano null.

    python collect_environment.py --model qwen2.5:3b --out evidence/environment.json --markdown evidence/hardware.md
"""
import argparse
import importlib.metadata
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def command(args, timeout=20):
    if not shutil.which(args[0]):
        return None
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, text=True, timeout=timeout).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def api(path, base):
    try:
        with urllib.request.urlopen(base + path, timeout=5) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def version_of(args, pattern=r'(\d+(?:\.\d+)+)'):
    out = command(args)
    m = re.search(pattern, out or '')
    return m.group(1) if m else None


def macos_hardware():
    """Campi tecnici da system_profiler/sysctl (whitelist esplicita)."""
    hw = {}
    data = command(['system_profiler', '-json', 'SPHardwareDataType', 'SPDisplaysDataType'], timeout=60)
    if data:
        d = json.loads(data)
        h = (d.get('SPHardwareDataType') or [{}])[0]
        hw.update(model_name=h.get('machine_name'), model_identifier=h.get('machine_model'), chip=h.get('chip_type'),
                  cpu_cores_description=h.get('number_processors'), memory=h.get('physical_memory'))
        gpus = [g for g in d.get('SPDisplaysDataType') or [] if g.get('sppci_device_type') == 'spdisplays_gpu']
        if gpus:
            g = gpus[0]
            metal = g.get('spdisplays_mtlgpufamilysupport') or ''
            hw.update(gpu_name=g.get('sppci_model'), gpu_cores=g.get('sppci_cores'),
                      metal_support=re.sub(r'^spdisplays_metal(\d+)$', r'Metal \1', metal) or None)
    sysctl = lambda k: command(['sysctl', '-n', k])  # noqa: E731
    mem = sysctl('hw.memsize')
    hw.update(memory_bytes=int(mem) if mem and mem.isdigit() else None,
              cpu_brand=sysctl('machdep.cpu.brand_string'),
              cpu_performance_cores=int(sysctl('hw.perflevel0.physicalcpu') or 0) or None,
              cpu_efficiency_cores=int(sysctl('hw.perflevel1.physicalcpu') or 0) or None,
              cpu_logical=int(sysctl('hw.logicalcpu') or 0) or None,
              arm64=sysctl('hw.optional.arm64') == '1',
              macos_version=command(['sw_vers', '-productVersion']), macos_build=command(['sw_vers', '-buildVersion']),
              swap=sysctl('vm.swapusage'),
              memory_note='Apple Silicon usa memoria unificata condivisa tra CPU e GPU: non esiste VRAM dedicata.')
    return hw


def collect(base='http://127.0.0.1:11434', model='qwen2.5:3b'):
    system = platform.system()
    disk = shutil.disk_usage('.')
    env = dict(collected_at=datetime.now(timezone.utc).isoformat(), os=system, os_release=platform.release(),
               architecture=platform.machine(), hardware=macos_hardware() if system == 'Darwin' else None,
               disk_free_gib=round(disk.free / 2**30, 1), disk_total_gib=round(disk.total / 2**30, 1),
               logical_cpus_visible=os.cpu_count(), python=platform.python_version(),
               sqlite_library=sqlite3.sqlite_version, jsonschema=importlib.metadata.version('jsonschema'),
               git=version_of(['git', '--version']), ollama_cli=version_of(['ollama', '--version']),
               ollama_version=api('/api/version', base), configured_model=model,
               installed_models=api('/api/tags', base), loaded_models=api('/api/ps', base))
    if system == 'Linux' and Path('/proc/meminfo').exists():
        m = re.search(r'MemTotal:\s+(\d+)', Path('/proc/meminfo').read_text())
        env['memory_bytes'] = int(m.group(1)) * 1024 if m else None
    env['gpu_nvidia'] = command(['nvidia-smi', '--query-gpu=name,memory.total,driver_version', '--format=csv,noheader'])
    env['notes'] = 'null = non rilevato. Nessun seriale, UUID, hostname, username o percorso personale viene raccolto.'
    return env


def markdown(env):
    h = env.get('hardware') or {}
    gib = lambda b: f'{b / 2**30:.0f} GiB' if b else 'n.d.'  # noqa: E731
    models = ', '.join(f"{m['name']} ({m['details'].get('parameter_size')}, {m['details'].get('quantization_level')})"
                       for m in (env.get('installed_models') or {}).get('models', [])) or 'n.d.'
    rows = [('Modello', f"{h.get('model_name')} ({h.get('model_identifier')})"), ('Chip', h.get('chip')),
            ('Architettura', env.get('architecture')),
            ('Core CPU', f"{h.get('cpu_performance_cores')} performance + {h.get('cpu_efficiency_cores')} efficiency"),
            ('GPU', f"{h.get('gpu_name')}, {h.get('gpu_cores')} core"), ('Metal', h.get('metal_support')),
            ('Memoria unificata', gib(h.get('memory_bytes'))), ('macOS', f"{h.get('macos_version')} ({h.get('macos_build')})"),
            ('Disco libero al rilevamento', f"{env.get('disk_free_gib')} GiB su {env.get('disk_total_gib')} GiB"),
            ('Python', env.get('python')), ('SQLite (libreria Python)', env.get('sqlite_library')),
            ('jsonschema', env.get('jsonschema')), ('Git', env.get('git')),
            ('Ollama', (env.get('ollama_version') or {}).get('version')), ('Modelli installati', models)]
    lines = ['# Scheda hardware e software', '', f"Rilevata il {env['collected_at']} con `collect_environment.py`.", '',
             '| Voce | Valore |', '|---|---|'] + [f'| {k} | {v} |' for k, v in rows]
    lines += ['', 'Apple Silicon usa memoria unificata condivisa tra CPU e GPU: non esiste VRAM dedicata.',
              'Non sono riportati numero di serie, UUID, hostname, nome utente o percorsi locali.']
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--url', default='http://127.0.0.1:11434')
    p.add_argument('--model', default='qwen2.5:3b')
    p.add_argument('--out', default='evidence/environment.json')
    p.add_argument('--markdown', help='scrive anche una scheda Markdown')
    a = p.parse_args()
    d = collect(a.url, a.model)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding='utf-8')
    if a.markdown:
        Path(a.markdown).write_text(markdown(d), encoding='utf-8')
    print(json.dumps(d, indent=2, ensure_ascii=False))
