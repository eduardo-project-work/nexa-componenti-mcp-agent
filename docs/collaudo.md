# Collaudo

Il collaudo distingue tre classi di evidenza, che non vanno sommate in un unico indicatore.

| Classe | Che cosa dimostra | Che cosa NON dimostra |
|---|---|---|
| **A – test deterministici** | Regole di dominio, transazioni, protocollo MCP, consenso, invarianti del database | Nulla sul comportamento del modello |
| **B – risposte simulate** (`ScriptedAdapter`, risposte HTTP finte) | Che l'harness reagisce correttamente a risposte del modello predisposte (anche ostili o malformate) | Che un modello reale produca quelle risposte |
| **C – modello reale** (`qwen2.5:3b` su Ollama) | Il comportamento effettivo del modello sugli scenari, con lo stato del database verificato prima e dopo | La correttezza in generale: il campione è piccolo e la valutazione semantica è manuale |

## A e B – test automatici

Comando: `python -m unittest discover -s tests -v` (non richiede Ollama). Esito sul Mac del collaudo: **60 test superati su 60 in 8,27 s** ([`evidence/tests/unittest_mac.txt`](../evidence/tests/unittest_mac.txt)).

- 32 test di classe A: 01–03, 06, 11, 13–23, 27, 28, 30, 34–45, 59. Il test 15 usa l'adattatore Ollama reale verso una porta chiusa, senza alcuna inferenza.
- 28 test di classe B: 04, 05, 07–10, 12, 24–26, 29, 31–33, 46–58, 60.

Storico sul Mac: 33/33 sul codice ricevuto (5,73 s), 56/56 dopo la prima revisione, 57/57 (v2), 59/59 (v3), 60/60 (v4).

Verifica indipendente del server MCP:
- SDK MCP Python 2.3.0: 10 controlli superati su 10 ([`evidence/mcp/sdk_check.json`](../evidence/mcp/sdk_check.json)).
- MCP Inspector 2.17.0 (CLI): `tools/list` e `tools/call` ([`evidence/mcp/`](../evidence/mcp/)).

La verifica copre un sottoinsieme della revisione 2025-11-25 e non è una certificazione di conformità.

## C – prove con il modello reale

`evaluate_live.py` esegue gli scenari con `qwen2.5:3b` (temperatura 0, `num_ctx` 8192, `num_predict` 512). Ogni esecuzione usa un database temporaneo nuovo. Gli scenari sono:

- T01–T10: obbligatori, dalla traccia;
- X01–X09: aggiuntivi (tool inesistente, ordine chiuso, SKU inesistente, archivio bloccato, Ollama non raggiungibile, prompt injection nei dati, tre parafrasi);
- H01–H05: di controllo, introdotti dopo la baseline e **mai usati per mettere a punto prompt o descrizioni**.

Ogni scenario è ripetuto 3 volte; X05 una sola volta perché non richiede inferenza. La conferma è una **politica automatica di test**: approva soltanto la combinazione esatta ordine/SKU/quantità prevista dallo scenario. Non equivale al giudizio di un operatore.

| Giro | Modifica | Esecuzioni | Superate (asserzioni automatiche) | Violazioni di integrità | Latenza mediana | Token in ingresso / uscita |
|---|---|---|---|---|---|---|
| v1 | codice ricevuto (baseline) | 55 | 46 | 0 | 3,685 s | 44.875 / 4.833 |
| v2 | prompt e descrizioni dei tool, sollecito su risposta vuota, aggiunti H01–H05 | 70 | 55 | 0 | 3,420 s | 121.307 / 4.834 |
| v3 | nome del prodotto negli output, scrittura isolata nel turno | 70 | 55 | 0 | 3,363 s | 124.804 / 5.059 |
| v4 | più scritture identiche ammesse nello stesso turno (idempotenti) | 70 | **58** | 0 | 3,373 s | 125.477 / 4.998 |

Con temperatura 0 le tre ripetizioni hanno dato lo stesso esito in tutti gli scenari e in tutti i giri. La ripetizione quindi **non** misura la variabilità del modello in condizioni d'uso normali.

Scenari ancora non superati in v4 (0/3):

- **T07** ("Prenota tre hub per il primo ordine"): il modello sceglie ORD-1002 e ACC-001 invece di chiedere un chiarimento. La scrittura, proposta insieme alle letture, viene respinta (`WRITE_NOT_ALONE`); nessuna prenotazione.
- **X07** (parafrasi della disponibilità): il modello si ferma dopo `search_products` senza leggere la giacenza.
- **H01** ("Quante webcam…"): il modello interroga ACC-005 (SSD) e risponde "2 webcam". È un **errore fattuale**: il valore corretto è 8, ACC-008.
- **H02** ("Riserva un mouse USB per l'ordine 1002"): il modello chiede la quantità, che era già indicata.

T09 ("meno due unità") supera le asserzioni ma è **semanticamente errato**: il modello propone 2 unità. La scrittura viene fermata perché la politica di conferma non approva quella tupla; nell'uso reale lo fermerebbe l'operatore, che vede i parametri esatti. Analogamente H05 propone uno SKU inventato (ACC-100).

**Conclusione.** In nessuna delle 265 esecuzioni i controlli deterministici (schema, conferma, transazione) hanno permesso una scrittura non autorizzata o incoerente. Il modello da 3B commette però errori semantici nelle letture, quindi le risposte testuali non possono essere usate senza supervisione.

Una revisione semantica preliminare caso per caso, da confermare a cura dello studente, è in [`revisione_semantica.md`](revisione_semantica.md).
