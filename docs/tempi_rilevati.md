# Tempi rilevati durante la revisione tecnica (2 dicembre 2026)

Questi valori sono **misurati** sul MacBook Pro 13" M1 (8 GB) del collaudo. Le durate del diagramma di Gantt (`docs/diagrams/08_gantt.svg`) sono invece **stime di pianificazione** in settimane relative e non vanno confrontate come se fossero ore registrate.

| Operazione | Valore misurato | Fonte |
|---|---|---|
| Download `qwen2.5:7b` (4,7 GB) | 96,8 s | log di `ollama pull` (non pubblicato: contiene solo barre di avanzamento) |
| Download `qwen2.5:3b` (1,9 GB) | 51,8 s | idem |
| Caricamento a freddo `qwen2.5:7b` | 50,6 s | `evidence/ollama/qwen2.5_7b_rejected/probe_qwen2.5_7b.json` |
| Caricamento a freddo `qwen2.5:3b` | 4,1 s | `evidence/ollama/qwen2.5_3b_selected/probe_qwen2.5_3b.json` |
| Velocità di generazione `qwen2.5:7b` | 1,2–8,7 token/s | idem |
| Velocità di generazione `qwen2.5:3b` | 26,5–27,7 token/s | idem |
| Suite unittest iniziale (33 test, codice ricevuto) | 5,728 s | registro locale della baseline |
| Suite unittest finale (60 test) | 8,270 s | `evidence/tests/unittest_mac.txt` |
| Prova generativa v1 (55 esecuzioni) | 240,5 s (223,1 s di inferenza) | `evidence/live_v1_baseline/` |
| Prova generativa v2 (70 esecuzioni) | 257,7 s (238,0 s di inferenza) | `evidence/live_v2/` |
| Prova generativa v3 (70 esecuzioni) | 259,3 s (241,8 s di inferenza) | `evidence/live_v3/` |
| Prova generativa v4 (70 esecuzioni) | 258,6 s (241,4 s di inferenza) | `evidence/live_v4/` |
| Latenza per task, v4 (min / mediana / max) | 1,194 / 3,373 / 7,450 s | `evidence/live_v4/summary.json` |

I tempi delle prove dipendono dallo stato della macchina (memoria occupata, swap, processi in background) e non sono un benchmark.
