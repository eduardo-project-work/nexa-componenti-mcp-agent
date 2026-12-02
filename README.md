# Nexa Componenti – server MCP e harness agentico per il back-office di magazzino

Prototipo didattico sviluppato per il Project Work del corso di laurea L-31 (traccia 26: *Integrazione di AI agent nel sistema informativo di un'impresa: sviluppo di un server MCP e del relativo harness agentico*).

**Autore del Project Work:** Eduardo Emmanuello.

**Nexa Componenti è un'impresa simulata.** Tutti i dati (prodotti, ordini, codici cliente) sono sintetici e definiti in `inventory.py`. Il prototipo non è un sistema pronto per la produzione.

Il sistema permette a un operatore di chiedere in italiano informazioni su catalogo, giacenze e ordini e di **proporre** prenotazioni di scorte. Un modello linguistico locale, servito da Ollama, sceglie quali strumenti invocare. I controlli deterministici dell'harness e del server applicano le regole aziendali, e la **conferma esplicita dell'operatore** autorizza ogni scrittura.

```
Operatore ──► cli.py ──► AgentHarness ──HTTP──► Ollama (qwen2.5:3b)
                              │
                              └─ StdioMcpClient ──JSON-RPC/stdio (MCP 2025-11-25)──► server.py ──► SQLite
```

Diagrammi completi in [`docs/diagrams/`](docs/diagrams/): architettura, casi d'uso, classi, ER, sequenza, ciclo agentico, controllo delle scritture e Gantt. Per ogni diagramma sono disponibili il sorgente Mermaid o Python, l'SVG e il PNG.

## Componenti

| File | Ruolo |
|---|---|
| `inventory.py` | Schema SQLite, dati sintetici, servizio applicativo con le 5 funzioni, transazione di prenotazione, idempotenza e verifica degli invarianti |
| `contracts.py` | Contratti dei tool in JSON Schema 2020-12 (ingresso, uscita, annotazioni); export in [`docs/tool_schemas.json`](docs/tool_schemas.json) |
| `server.py` | Server MCP: JSON-RPC 2.0 su stdio, `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call` |
| `consent.py` | Prova di consenso HMAC-SHA256 sui parametri approvati (nonce e scadenza di 30 s) |
| `harness.py` | Client MCP, adattatore Ollama, ciclo agentico con limiti e controlli, log JSONL |
| `cli.py` | Interfaccia a riga di comando (`init`, `demo`, `ask`, `check`) |
| `evaluate_live.py` | Prove generative con modello reale (scenari T01–T10, X01–X09, H01–H05) |
| `collect_environment.py` | Rilevazione di hardware, software e stato di Ollama, senza dati identificativi |
| `scripts/` | Collaudo del modello (`probe_model.py`), verifica con l'SDK MCP ufficiale (`mcp_sdk_check.py`), export degli schemi, Gantt, filtro privacy |
| `tests/` | Test automatici (`unittest`) |
| `evidence/` | Evidenze reali delle esecuzioni, filtrate da dati personali |

I cinque tool: `search_products`, `get_stock`, `get_order`, `create_reservation` (unica scrittura) e `get_reservation`.

## Requisiti

- Python 3.11 o successivo (collaudo con 3.13.1); unica dipendenza diretta: `jsonschema`, con le dipendenze transitive fissate in `requirements.txt`.
- Per le prove generative: [Ollama](https://ollama.com/download) e il modello `qwen2.5:3b` (circa 1,9 GB).
- Il collaudo documentato è stato eseguito su MacBook Pro 13" M1 (2020), 8 GB di memoria unificata, macOS 26.2, Ollama 0.40.19 ([scheda](evidence/hardware.md)).

## Installazione

```sh
git clone https://github.com/eduardo-project-work/nexa-componenti-mcp-agent.git
cd nexa-componenti-mcp-agent
python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Esecuzione

```sh
python cli.py --db nexa.sqlite init            # crea il database sintetico (non sovrascrive un archivio esistente)
python cli.py --db nexa.sqlite check           # verifica degli invarianti
python -m unittest discover -s tests -v        # test automatici (non richiedono Ollama)
python cli.py --db nexa.sqlite demo            # piano deterministico, nessun LLM: digitare CONFERMO
```

Con il modello reale:

```sh
ollama pull qwen2.5:3b
ollama serve                                   # solo se il servizio non è già attivo
python cli.py --db nexa.sqlite ask "Quante unità disponibili ci sono di ACC-001?"
python cli.py --db nexa.sqlite ask "Prenota tre unità di ACC-001 per l’ordine ORD-1001."
```

Prima di ogni scrittura la CLI mostra i parametri esatti e chiede di digitare `CONFERMO`. Qualsiasi altro input interrompe il task con stato `DENIED`. Gli eventi vengono registrati in `evidence/session.jsonl`, escluso da Git.

## Riproduzione delle prove

```sh
python collect_environment.py --model qwen2.5:3b --out evidence/environment.json --markdown evidence/hardware.md
python scripts/probe_model.py --model qwen2.5:3b --out evidence/ollama/probe.json
python evaluate_live.py --model qwen2.5:3b --repeats 3 --out evidence/live_rerun
# verifica indipendente MCP (SDK ufficiale in un ambiente separato)
python -m venv .venv-sdk && .venv-sdk/bin/pip install mcp
.venv-sdk/bin/python scripts/mcp_sdk_check.py --python .venv/bin/python --out evidence/mcp/sdk_check.json
# in alternativa: npx @modelcontextprotocol/inspector --cli .venv/bin/python server.py --db nexa.sqlite --method tools/list
```

Ogni scenario generativo usa un database temporaneo nuovo, quindi `nexa.sqlite` non viene mai modificato. In `evaluate_live.py` la conferma è una **politica automatica di test**: approva solo l'esatta combinazione ordine/SKU/quantità prevista dallo scenario e non equivale al giudizio di un operatore. Con temperatura 0 gli esiti sono risultati stabili sulla stessa macchina, ma su hardware o versioni diverse possono cambiare.

## Evidenze

Il percorso completo delle prove è descritto in [`docs/collaudo.md`](docs/collaudo.md).

- [`evidence/hardware.md`](evidence/hardware.md), [`evidence/environment.json`](evidence/environment.json): macchina e software rilevati.
- [`evidence/ollama/`](evidence/ollama/): `ollama list/show/ps`, `/api/show`, misure di caricamento e generazione per `qwen2.5:3b` (modello scelto) e `qwen2.5:7b` (scartato perché non entra interamente nella memoria utilizzabile dalla GPU: 27 livelli su 29, con caricamento e generazione molto più lenti).
- [`evidence/mcp/`](evidence/mcp/): verifica con SDK MCP Python e MCP Inspector CLI.
- [`evidence/tests/`](evidence/tests/): esiti dei test automatici sul Mac.
- [`evidence/live_v1_baseline/`](evidence/live_v1_baseline/), [`evidence/live_v2/`](evidence/live_v2/), [`evidence/live_v3/`](evidence/live_v3/), [`evidence/live_v4/`](evidence/live_v4/): prove generative (JSON, CSV, log JSONL di ogni esecuzione). Sintesi e confronto in [`docs/collaudo.md`](docs/collaudo.md), revisione semantica in [`docs/revisione_semantica.md`](docs/revisione_semantica.md), tempi misurati in [`docs/tempi_rilevati.md`](docs/tempi_rilevati.md).
- [`evidence/reference_build/`](evidence/reference_build/): evidenze della versione di riferimento precedente (ambiente Linux controllato, senza Ollama).

## Limiti dichiarati

- MCP: è implementata la revisione **2025-11-25** (handshake `initialize`), solo tool su stdio. La revisione corrente della specifica è la 2026-07-28. La verifica copre un sottoinsieme del protocollo e non costituisce una certificazione di conformità.
- Il modello da 3 miliardi di parametri commette errori semantici: nel giro v4, 58 esecuzioni su 70 superano le asserzioni automatiche; restano errori nella scelta dello SKU per nome (H01), nelle richieste ambigue (T07) e nelle risposte incomplete (X07, H02). I controlli deterministici impediscono scritture non autorizzate o incoerenti, ma non garantiscono che le risposte testuali siano corrette: serve la supervisione dell'operatore.
- Il prototipo non prevede autenticazione multiutente né annullamento delle prenotazioni. I log JSONL non sono un registro di audit immutabile.
- Licenza del modello: `qwen2.5:3b` è distribuito con la *Qwen Research License* (non Apache 2.0). Un uso commerciale richiederebbe una verifica della licenza o un modello diverso.
