"""Genera il diagramma di Gantt (SVG) della pianificazione del progetto.

La pianificazione è una STIMA espressa in settimane relative (S1...S10), non una
ricostruzione di date o ore di lavoro effettivamente misurate. I tempi misurati nella
revisione tecnica sono riportati separatamente in docs/tempi_rilevati.md.

    python scripts/make_gantt.py docs/diagrams/08_gantt.svg
"""
import sys
from pathlib import Path
from xml.sax.saxutils import escape

# (id, fase, attività, inizio settimana (0-based, frazioni di settimana), durata settimane, dipendenze, ore stimate)
PHASES = [
    ('F1', 'Analisi', 'Analisi della traccia', 0.0, 0.5, '-', 4),
    ('F2', 'Analisi', 'Studio del processo aziendale', 0.5, 1.0, 'F1', 8),
    ('F3', 'Analisi', 'Definizione dei requisiti', 1.0, 1.0, 'F2', 8),
    ('F4', 'Progettazione', 'Progettazione del database', 2.0, 1.0, 'F3', 8),
    ('F5', 'Progettazione', 'Definizione dei contratti dei tool', 2.5, 1.0, 'F3', 6),
    ('F6', 'Sviluppo', 'Sviluppo del back-end (servizio di magazzino)', 3.0, 1.5, 'F4', 12),
    ('F7', 'Sviluppo', 'Implementazione del server MCP', 3.5, 1.5, 'F5, F6', 12),
    ('F8', 'Sviluppo', 'Sviluppo dell’harness agentico', 4.5, 1.5, 'F7', 14),
    ('F9', 'Sviluppo', 'Configurazione di Ollama e scelta del modello', 5.5, 0.5, 'F8', 4),
    ('F10', 'Collaudo', 'Test automatici (A e B)', 4.0, 3.0, 'F6, F7, F8', 10),
    ('F11', 'Collaudo', 'Test generativi con modello reale (C)', 6.0, 1.0, 'F9, F10', 8),
    ('F12', 'Collaudo', 'Correzione degli errori e regressione', 6.5, 1.5, 'F10, F11', 8),
    ('F13', 'Rilascio', 'Preparazione del repository GitHub', 7.5, 0.5, 'F12', 4),
    ('F14', 'Rilascio', 'Revisione della documentazione e della relazione', 7.5, 1.5, 'F12', 12),
    ('F15', 'Rilascio', 'Verifica conclusiva e consegna', 9.0, 0.5, 'F13, F14', 4),
]
COLORS = {'Analisi': '#4C78A8', 'Progettazione': '#72B7B2', 'Sviluppo': '#F58518', 'Collaudo': '#E45756', 'Rilascio': '#54A24B'}
WEEKS = 10


def svg():
    left, top, row, week_w = 380, 92, 30, 72
    width = left + WEEKS * week_w + 30
    height = top + len(PHASES) * row + 70
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
           'font-family="Arial, Helvetica, sans-serif">', f'<rect width="{width}" height="{height}" fill="white"/>',
           f'<text x="10" y="24" font-size="17" font-weight="bold">Pianificazione stimata del Project Work (settimane relative)</text>',
           f'<text x="10" y="46" font-size="12" fill="#444">Stima di progetto, non misura delle ore svolte. Barre = durata pianificata; '
           'frecce = dipendenze principali.</text>']
    for w in range(WEEKS + 1):
        x = left + w * week_w
        out.append(f'<line x1="{x}" y1="{top - 8}" x2="{x}" y2="{top + len(PHASES) * row}" stroke="#ddd"/>')
        if w < WEEKS:
            out.append(f'<text x="{x + week_w / 2}" y="{top - 14}" font-size="12" text-anchor="middle">S{w + 1}</text>')
    pos = {}
    for i, (pid, phase, name, start, dur, deps, hours) in enumerate(PHASES):
        y = top + i * row
        if i % 2 == 0:
            out.append(f'<rect x="0" y="{y}" width="{width}" height="{row}" fill="#f7f7f7" opacity="0.6"/>')
        out.append(f'<text x="10" y="{y + 20}" font-size="12.5"><tspan font-weight="bold">{pid}</tspan> {escape(name)}</text>')
        x0, x1 = left + start * week_w, left + (start + dur) * week_w
        out.append(f'<rect x="{x0:.1f}" y="{y + 6}" width="{x1 - x0:.1f}" height="{row - 12}" rx="3" fill="{COLORS[phase]}"/>')
        out.append(f'<text x="{x1 + 4:.1f}" y="{y + 19}" font-size="10.5" fill="#333">{hours} h</text>')
        pos[pid] = (x0, x1, y + row / 2)
    for pid, phase, name, start, dur, deps, hours in PHASES:
        for d in [x.strip() for x in deps.split(',') if x.strip() != '-']:
            sx, sy = pos[d][1], pos[d][2]
            ex, ey = pos[pid][0], pos[pid][2]
            out.append(f'<path d="M{sx:.1f},{sy:.1f} C{sx + 14:.1f},{sy:.1f} {ex - 14:.1f},{ey:.1f} {ex:.1f},{ey:.1f}" '
                       'fill="none" stroke="#555" stroke-width="0.8" marker-end="url(#a)"/>')
    out.insert(1, '<defs><marker id="a" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
                  '<path d="M0,0 L6,3 L0,6 z" fill="#555"/></marker></defs>')
    ly = top + len(PHASES) * row + 30
    lx = 10
    for phase, color in COLORS.items():
        out.append(f'<rect x="{lx}" y="{ly - 11}" width="14" height="14" fill="{color}"/>'
                   f'<text x="{lx + 20}" y="{ly}" font-size="12">{phase}</text>')
        lx += 130
    total = sum(p[6] for p in PHASES)
    out.append(f'<text x="{lx + 10}" y="{ly}" font-size="12">Totale stimato: {total} h</text>')
    out.append('</svg>')
    return '\n'.join(out)


if __name__ == '__main__':
    target = Path(sys.argv[1] if len(sys.argv) > 1 else 'docs/diagrams/08_gantt.svg')
    target.write_text(svg(), encoding='utf-8')
    print(target, sum(p[6] for p in PHASES), 'ore stimate')
