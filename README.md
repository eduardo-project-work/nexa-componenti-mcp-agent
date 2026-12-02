# Nexa Componenti – MCP e harness agentico

Versione di riferimento ricostruita a partire dalla relazione del Project Work L-31, traccia 26. Dataset interamente sintetico. Non è il repository originale, che non è stato fornito. Il progetto contiene un server MCP 2025-11-25 (profilo locale tools/stdio), cinque strumenti e un harness esplicito, non un SDK agentico. Non è un sistema pronto per la produzione.

**Autore del Project Work:** Eduardo Emmanuello.

## Avvio (Python 3.11 o successivo)

```sh
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell, in alternativa: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python cli.py --db nexa.sqlite init
python -m unittest discover -s tests -v
python cli.py --db nexa.sqlite demo
```

La demo usa un piano deterministico (nessuna inferenza). Scrivere esattamente `CONFERMO` per accettare la proposta. Il database persiste: usare un nuovo nome per un nuovo scenario, non cancellare quello in uso. Il programma registra eventi e ricevute in `evidence/session.jsonl`. I dati dimostrativi sono definiti in `inventory.py`.

## Modello effettivo e macchina Ollama (da completare sul PC di Eduardo)

Installare Ollama dal sito ufficiale https://ollama.com/download; avviare il servizio (`ollama serve` solo se non già in esecuzione). In un altro terminale:

```sh
ollama pull qwen2.5:7b
ollama list
ollama show qwen2.5:7b
python cli.py --db nexa.sqlite ask "Quanti pezzi di ACC-001 sono disponibili?" --model qwen2.5:7b
ollama ps
python collect_environment.py --model qwen2.5:7b --out evidence/environment_eduardo.json
python evaluate_live.py --model qwen2.5:7b --out evidence/live
```

Il modello proposto ha circa 7 miliardi di parametri e i pesi del tag occupano circa 4,7 GB secondo la libreria Ollama. Requisiti di progetto consigliati: 16 GB RAM, spazio disco libero almeno 10 GB, GPU opzionale (preferibile 8 GB VRAM o memoria unificata adeguata). Sono indicazioni di dimensionamento, non caratteristiche misurate. Il contesto è limitato a 8192 token nell'adattatore; prestazioni e memoria dipendono da quantizzazione, contesto, backend e hardware. Se il modello non è disponibile o non supporta correttamente i tool, registrare il problema e scegliere un tag alternativo verificato.

Conservare l'output effettivo di `ollama --version`, `ollama list`, `ollama show`, `ollama ps` dopo il caricamento, modello/digest/quantizzazione, CPU, RAM e GPU/VRAM effettive. Il collector registra dati disponibili senza inventare quelli mancanti. Su Linux senza NVIDIA, usare anche `lspci`/strumenti del sistema; su macOS controllare Informazioni di sistema; su Windows Gestione attività. Evitare seriali e dati identificativi. Se si usa un servizio remoto, descrivere la macchina server, non il computer client.

`evaluate_live.py` utilizza il vero endpoint `/api/chat`, dieci richieste, un database nuovo per ciascuna e una politica di consenso automatica solo per test (G04 e G06, limitati ai parametri attesi; G06 deve essere respinto dal database). Il controllo dello stato è automatico; la correttezza semantica dei risultati va valutata a mano. In caso di errore Ollama si ferma senza inventare dati. Il file di ambiente controllato fornito non documenta il PC di Eduardo; non è una prova che Ollama sia stato caricato.

## File principali
- `inventory.py`: schema, dati, query parametrizzate, transazione e idempotenza.
- `contracts.py`: schemi JSON Schema 2020-12; `docs/tool_schemas.json` è l'export.
- `server.py`: server JSON-RPC/MCP stdio.
- `consent.py`: HMAC su parametri, nonce e scadenza (confine locale, non autenticazione multiutente).
- `harness.py`: client, adattatori, ciclo, condizioni di arresto, log e ricevute.
- `cli.py`: interfaccia a riga di comando.
- `tests/test_nexa.py`: 33 test automatici, inclusi casi deterministici, DB e protocollo.
- `evidence/test_report.txt`, `demo.jsonl`, `demo_result.json`: evidenze effettive della versione ricostruita.
- `collect_environment.py`, `evaluate_live.py`: raccolta hardware e prova generativa da eseguire.

## Repository remoto obbligatorio per Pegaso

Non è ancora stato pubblicato. Creare un repository GitHub (es. `nexa-componenti-mcp`), vuoto, nell'account dello studente. Verificare quali permessi chiede l'ateneo; in alternativa rendere disponibile un repository privato al docente. Evitare credenziali, database reali, file `.env` e log con informazioni personali. Il dataset qui incluso è sintetico.

```sh
git init
git add .
git commit -m "Nexa Componenti: prototipo MCP e harness"
git branch -M main
git remote add origin https://github.com/NOME-ACCOUNT/nexa-componenti-mcp.git
git push -u origin main
```

Se si usa il bundle Git allegato, clonarlo con `git clone nexa-componenti.bundle nexa-componenti-mcp`, poi configurare il nuovo remoto (rimuovere `origin` del bundle oppure usare `git remote set-url origin ...`). Non inserire il link di esempio nel Project Work: sostituire il segnaposto con l'URL effettivo e verificare da un browser separato che il docente possa aprirlo e scaricare il codice. Dopo la prova reale, aggiungere al repository le evidenze depurate da dati personali e aggiornare la relazione con i dati misurati.

## Limiti

MCP limitato alla revisione e al profilo dichiarati; nessuna certificazione di conformità, nessuna autenticazione multiutente, nessun rilascio delle prenotazioni. Un errore di trasporto durante una scrittura lascia l'esito incerto: verificare `request_key` prima di riprovare. Le chiavi sono stabili all'interno di un task, non tra task differenti. I risultati deterministici non misurano il ragionamento del LLM. I log non sono un audit immutabile. Il servizio Ollama deve essere locale o fidato; il modello non va esposto direttamente al database. Il consenso riguarda dati concreti, e non va delegato al modello.
