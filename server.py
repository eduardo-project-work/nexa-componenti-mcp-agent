"""Server MCP di Nexa Componenti: revisione 2025-11-25, profilo locale tools + trasporto stdio.

Ogni riga di stdin è un messaggio JSON-RPC 2.0; ogni risposta è scritta su stdout su una
sola riga. Su stdout non viene scritto nient'altro (eventuali diagnostiche vanno su stderr).
Implementati: initialize, notifications/initialized, ping, tools/list, tools/call.
Non implementati: risorse, prompt, sampling, notifiche di progresso, trasporto HTTP.
"""
import argparse
import json
import os
import sqlite3
import sys

from jsonschema import ValidationError

from consent import ConsentSigner
from contracts import SPECS, TOOLS, WRITE, envelope, failure, success, validate
from inventory import Database, DomainError, InventoryService

PROTOCOL_VERSION = '2025-11-25'
SERVER_INFO = {'name': 'nexa-inventory', 'title': 'Nexa Componenti – magazzino', 'version': '1.1.0'}
CONSENT_META_KEY = 'nexa/consent'


class ToolRegistry:
    """Collega i nomi pubblicati alle funzioni del servizio e applica validazione e consenso."""

    def __init__(self, service, signer):
        self.service = service
        self.signer = signer

    def call(self, params):
        name = params.get('name')
        args = params.get('arguments', {})
        if name not in SPECS:
            raise KeyError('Tool sconosciuto')  # errore di protocollo (-32602)
        try:
            validate(SPECS[name][1], args)
            if name == WRITE:
                proof = (params.get('_meta') or {}).get(CONSENT_META_KEY, {})
                if not self.signer.verify(name, args, proof):
                    raise DomainError('CONSENT_REQUIRED', 'Conferma assente o non valida')
            result = success(getattr(self.service, name)(**args))
        except ValidationError:
            result = failure('INVALID_ARGUMENTS', 'Parametri non conformi')
        except DomainError as e:
            result = failure(e.code, str(e))
        except sqlite3.Error:
            result = failure('STORAGE_UNAVAILABLE', 'Archivio non disponibile', retryable=True)
        validate(envelope(SPECS[name][2]), result)  # il server rispetta il proprio outputSchema
        return {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}],
                'structuredContent': result, 'isError': not result['ok']}


class JsonRpcServer:
    def __init__(self, registry):
        self.registry = registry
        self.initialized = False  # initialize ricevuto
        self.ready = False        # notifications/initialized ricevuta

    def dispatch(self, message):
        """Restituisce la risposta (dict) oppure None per le notifiche."""
        if not isinstance(message, dict):
            return self.error(None, -32600, 'Invalid Request')
        rid = message.get('id')
        method = message.get('method')
        params = message.get('params', {})
        if message.get('jsonrpc') != '2.0' or not isinstance(method, str) or not isinstance(params, dict):
            return self.error(rid if isinstance(rid, (str, int)) else None, -32600, 'Invalid Request')
        if 'id' not in message:  # notifica: nessuna risposta
            if method == 'notifications/initialized' and self.initialized:
                self.ready = True
            return None
        if not isinstance(rid, (str, int)) or isinstance(rid, bool):  # MCP: id stringa o intero, mai null
            return self.error(None, -32600, 'Invalid Request')
        try:
            if method == 'initialize':
                if self.initialized:
                    return self.error(rid, -32600, 'Already initialized')
                self.initialized = True
                # Una sola revisione supportata: la si restituisce in ogni caso; il client decide se proseguire.
                result = {'protocolVersion': PROTOCOL_VERSION,
                          'capabilities': {'tools': {'listChanged': False}},
                          'serverInfo': SERVER_INFO,
                          'instructions': 'Strumenti di magazzino Nexa Componenti (dati sintetici). '
                                          'create_reservation richiede la conferma dell’operatore.'}
            elif method == 'ping':
                result = {}
            elif not self.ready:
                return self.error(rid, -32600, 'Not initialized')
            elif method == 'tools/list':
                result = {'tools': TOOLS}
            elif method == 'tools/call':
                result = self.registry.call(params)
            else:
                return self.error(rid, -32601, 'Method not found')
            return {'jsonrpc': '2.0', 'id': rid, 'result': result}
        except (KeyError, TypeError, ValueError):
            return self.error(rid, -32602, 'Invalid params')
        except Exception as e:  # nessun traceback su stdout; diagnostica minima su stderr
            print(f'nexa-inventory: errore interno {type(e).__name__}', file=sys.stderr, flush=True)
            return self.error(rid, -32603, 'Internal error')

    @staticmethod
    def error(rid, code, message):
        return {'jsonrpc': '2.0', 'id': rid, 'error': {'code': code, 'message': message}}

    def run(self, stdin=sys.stdin, stdout=sys.stdout):
        for line in stdin:
            if not line.strip():
                continue
            try:
                response = self.dispatch(json.loads(line))
            except json.JSONDecodeError:
                response = self.error(None, -32700, 'Parse error')
            if response is not None:
                stdout.write(json.dumps(response, ensure_ascii=False) + '\n')
                stdout.flush()


def main():
    p = argparse.ArgumentParser(description='Server MCP stdio di Nexa Componenti')
    p.add_argument('--db', required=True, help='percorso del database SQLite')
    a = p.parse_args()
    secret = os.environ.get('NEXA_SECRET')  # fornito dall'harness; altrimenti nessuna scrittura è firmabile
    signer = ConsentSigner(bytes.fromhex(secret) if secret else os.urandom(32))
    JsonRpcServer(ToolRegistry(InventoryService(Database(a.db)), signer)).run()


if __name__ == '__main__':
    main()
