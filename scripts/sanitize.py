"""Filtro di privacy per le evidenze da pubblicare.

Sostituisce nei file di testo: la cartella home dell'utente con `~`, il percorso del progetto
con `PROJECT_ROOT`, il nome utente e il nome host con segnaposto neutri. Non altera i valori
tecnici (digest, metriche, risultati).

    python scripts/sanitize.py FILE [FILE ...]          # riscrive i file in loco
    python scripts/sanitize.py --check DIR              # segnala i file che contengono dati locali
"""
import argparse
import getpass
import os
import re
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def replacements():
    home = str(Path.home())
    user = getpass.getuser()
    host = socket.gethostname().split('.')[0]
    pairs = [(str(ROOT.parent), 'PROJECT_ROOT/..'), (str(ROOT), 'PROJECT_ROOT'), (home, '~'),
             ('/private' + str(Path(os.environ.get('TMPDIR', '/tmp')).resolve()).removeprefix('/private'), 'TMPDIR')]
    pairs = [(a, b) for a, b in pairs if a and len(a) > 4]
    words = [w for w in {user, host} if w and len(w) > 2]
    return pairs, words


def clean(text):
    pairs, words = replacements()
    for a, b in pairs:
        text = text.replace(a, b)
    for w in words:
        text = re.sub(re.escape(w), 'LOCAL_USER' if w == getpass.getuser() else 'LOCAL_HOST', text, flags=re.I)
    return text


def check(directory):
    pairs, words = replacements()
    needles = [a for a, _ in pairs] + words + ['/Users/', '/home/']
    bad = []
    for f in Path(directory).rglob('*'):
        if f.is_file() and '.git' not in f.parts and '.venv' not in f.parts and f.resolve() != Path(__file__).resolve():
            try:
                t = f.read_text(encoding='utf-8')
            except (UnicodeDecodeError, OSError):
                continue
            if any(n.lower() in t.lower() for n in needles):
                bad.append(str(f.relative_to(directory)))
    return bad


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('paths', nargs='+')
    p.add_argument('--check', action='store_true')
    a = p.parse_args()
    if a.check:
        found = [x for d in a.paths for x in check(d)]
        print('\n'.join(found) if found else 'Nessun dato locale trovato')
        sys.exit(1 if found else 0)
    for path in a.paths:
        f = Path(path)
        f.write_text(clean(f.read_text(encoding='utf-8')), encoding='utf-8')
