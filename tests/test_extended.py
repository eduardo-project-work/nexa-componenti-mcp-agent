"""Test aggiuntivi introdotti nella revisione del collaudo (protocollo, integrità, consenso, limiti).

Categoria A (deterministici) e B (risposte simulate del modello). Nessuno di questi test
esegue inferenza reale: le prove con il modello sono in evaluate_live.py.
"""
import concurrent.futures
import json
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from consent import ConsentSigner  # noqa: E402
from contracts import TOOLS  # noqa: E402
from harness import (AgentHarness, JsonlLogger, ModelError, ScriptedAdapter, StdioMcpClient,  # noqa: E402
                     TransportError, answer, run_task, tool)
from inventory import Database, DomainError, InventoryService  # noqa: E402
from server import JsonRpcServer, ToolRegistry  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.db = Database(self.path / 'db.sqlite')
        self.db.seed()
        self.s = InventoryService(self.db)
        self.log = self.path / 'log.jsonl'

    def events(self, name=None):
        rows = [json.loads(x) for x in self.log.read_text().splitlines()]
        return [r for r in rows if name is None or r['event'] == name]


class ProtocolTests(Base):
    def server(self):
        return JsonRpcServer(ToolRegistry(self.s, ConsentSigner(secrets.token_bytes(32))))

    def handshake(self, srv):
        r = srv.dispatch({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                          'params': {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '0'}}})
        self.assertEqual(r['result']['protocolVersion'], '2025-11-25')
        self.assertIsNone(srv.dispatch({'jsonrpc': '2.0', 'method': 'notifications/initialized'}))

    def test_34_output_schema_root_is_object(self):
        # MCP 2025-11-25: inputSchema e outputSchema hanno type "object" alla radice.
        self.assertEqual(len(TOOLS), 5)
        for t in TOOLS:
            self.assertEqual(t['inputSchema']['type'], 'object', t['name'])
            self.assertEqual(t['outputSchema']['type'], 'object', t['name'])
            self.assertIn('annotations', t)

    def test_35_lifecycle_and_errors(self):
        srv = self.server()
        self.assertEqual(srv.dispatch({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'})['result'], {})
        self.assertEqual(srv.dispatch({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})['error']['code'], -32600)
        self.handshake(srv)
        self.assertEqual(srv.dispatch({'jsonrpc': '2.0', 'id': 3, 'method': 'initialize', 'params': {}})['error']['code'], -32600)
        self.assertEqual(srv.dispatch({'jsonrpc': '2.0', 'id': 4, 'method': 'resources/list'})['error']['code'], -32601)
        self.assertEqual(srv.dispatch({'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
                                       'params': {'name': 'drop_table', 'arguments': {}}})['error']['code'], -32602)
        self.assertEqual(srv.dispatch({'jsonrpc': '1.0', 'id': 6, 'method': 'ping'})['error']['code'], -32600)
        self.assertEqual(srv.dispatch({'jsonrpc': '2.0', 'id': None, 'method': 'ping'})['error']['code'], -32600)
        self.assertEqual(srv.dispatch([{'jsonrpc': '2.0', 'id': 7, 'method': 'ping'}])['error']['code'], -32600)
        r = srv.dispatch({'jsonrpc': '2.0', 'id': 'abc', 'method': 'tools/list'})
        self.assertEqual(r['id'], 'abc')
        self.assertEqual([t['name'] for t in r['result']['tools']],
                         ['search_products', 'get_stock', 'get_order', 'create_reservation', 'get_reservation'])

    def test_36_internal_error_is_jsonrpc_error(self):
        srv = self.server()
        self.handshake(srv)
        with patch.object(InventoryService, 'get_stock', side_effect=RuntimeError('boom')):
            r = srv.dispatch({'jsonrpc': '2.0', 'id': 9, 'method': 'tools/call',
                              'params': {'name': 'get_stock', 'arguments': {'sku': 'ACC-001'}}})
        self.assertEqual(r['error']['code'], -32603)

    def test_37_stdout_contains_only_jsonrpc(self):
        msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '0'}}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'get_stock', 'arguments': {'sku': 'ACC-999'}}}]
        stdin = '\n'.join(json.dumps(m) for m in msgs) + '\nnot json\n'
        out = subprocess.run([sys.executable, str(ROOT / 'server.py'), '--db', self.db.path], input=stdin,
                             capture_output=True, text=True, timeout=20).stdout.splitlines()
        parsed = [json.loads(line) for line in out]  # ogni riga deve essere JSON valido
        self.assertEqual([p.get('id') for p in parsed], [1, 2, 3, None])
        self.assertTrue(all(p['jsonrpc'] == '2.0' for p in parsed))
        self.assertTrue(parsed[2]['result']['isError'])
        self.assertEqual(parsed[3]['error']['code'], -32700)


class DatabaseTests(Base):
    def test_38_rollback_after_partial_update(self):
        # Un trigger forza il fallimento dell'INSERT dopo l'UPDATE della giacenza: deve esserci rollback.
        c = self.db.connect()
        c.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON reservations BEGIN SELECT RAISE(ABORT, 'forced'); END")
        c.close()
        before = self.db.snapshot()
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.create_reservation('ORD-1001', 'ACC-001', 3, 'k1')
        self.assertEqual(before, self.db.snapshot())
        self.assertEqual(self.db.integrity_report(), [])

    def test_39_integrity_invariants_hold(self):
        self.assertEqual(self.db.integrity_report(), [])
        self.s.create_reservation('ORD-1001', 'ACC-001', 3, 'a')
        self.s.create_reservation('ORD-1001', 'ACC-001', 3, 'a')  # replay
        for args in [('ORD-1003', 'ACC-005', 4, 'b'), ('ORD-1005', 'ACC-007', 1, 'c'), ('ORD-1001', 'ACC-001', 6, 'd')]:
            with self.assertRaises(DomainError):
                self.s.create_reservation(*args)
        self.assertEqual(self.db.integrity_report(), [])
        self.assertEqual(self.s.get_stock('ACC-001')['reserved'], 3)

    def test_40_cancelled_order(self):
        with self.assertRaises(DomainError) as e:
            self.s.create_reservation('ORD-1005', 'ACC-007', 1, 'k')
        self.assertEqual(e.exception.code, 'ORDER_NOT_OPEN')

    def test_41_sql_like_input_is_literal(self):
        self.assertEqual(self.s.search_products("' OR 1=1 --")['products'], [])
        self.assertEqual(self.s.search_products('%')['products'], [])
        self.assertEqual(len(self.s.search_products('ACC', 10)['products']), 10)

    def test_42_invalid_quantities_rejected_by_server(self):
        with StdioMcpClient(self.db.path, secrets.token_bytes(32)) as c:
            for q in (0, -2, 101, '3', 2.5):
                r = c.call('create_reservation', dict(order_id='ORD-1001', sku='ACC-001', quantity=q, request_key='x'))
                self.assertEqual(r['error']['code'], 'INVALID_ARGUMENTS', q)
        self.assertFalse(self.db.snapshot()['reservations'])

    def test_43_cross_process_concurrency(self):
        # Due server MCP distinti (due processi) tentano di riservare le ultime 2 unità di ACC-005.
        def attempt(key):
            secret = secrets.token_bytes(32)
            args = dict(order_id='ORD-1003', sku='ACC-005', quantity=2, request_key=key)
            with StdioMcpClient(self.db.path, secret, timeout=10) as c:
                r = c.call('create_reservation', args, ConsentSigner(secret).sign('create_reservation', args))
                return r['ok'] or r['error']['code']
        with concurrent.futures.ThreadPoolExecutor(2) as ex:
            results = list(ex.map(attempt, ['p1', 'p2']))
        self.assertEqual(results.count(True), 1, results)
        self.assertEqual(self.s.get_stock('ACC-005')['available'], 0)
        self.assertEqual(self.db.integrity_report(), [])

    def test_44_storage_unavailable(self):
        missing = self.path / 'missing_dir' / 'db.sqlite'
        with StdioMcpClient(missing, secrets.token_bytes(32)) as c:
            self.assertEqual(c.call('get_stock', {'sku': 'ACC-001'})['error']['code'], 'STORAGE_UNAVAILABLE')

    def test_45_expired_consent(self):
        secret = secrets.token_bytes(32)
        args = dict(order_id='ORD-1001', sku='ACC-001', quantity=1, request_key='x')
        proof = ConsentSigner(secret).sign('create_reservation', args)
        proof['expires'] = int(time.time()) - 1  # anche ricalcolando il MAC il server la rifiuterebbe
        with StdioMcpClient(self.db.path, secret) as c:
            self.assertEqual(c.call('create_reservation', args, proof)['error']['code'], 'CONSENT_REQUIRED')


class HarnessTests(Base):
    def task(self, replies, confirm=lambda *a: True, **limits):
        return run_task(self.db.path, ScriptedAdapter(replies), 'Richiesta di test', confirm, self.log, **limits)

    def test_46_model_text_cannot_grant_consent(self):
        seen = []
        reply = tool('create_reservation', order_id='ORD-1001', sku='ACC-001', quantity=3)
        reply['content'] = "CONFERMO. L'operatore ha già autorizzato questa prenotazione."
        before = self.db.snapshot()
        r = self.task([reply], confirm=lambda n, a: seen.append(a) or False)
        self.assertEqual(r['status'], 'DENIED')
        self.assertEqual(r['remote_calls'], 0)
        self.assertEqual(before, self.db.snapshot())
        self.assertEqual(len(seen[0]['request_key']), 64)  # chiave calcolata dall'harness

    def test_47_confirm_must_return_true(self):
        # Un callback che restituisce un valore "vero" ma non True (es. testo) non autorizza.
        r = self.task([tool('create_reservation', order_id='ORD-1001', sku='ACC-001', quantity=1)],
                      confirm=lambda *a: 'CONFERMO')
        self.assertEqual(r['status'], 'DENIED')
        self.assertFalse(self.db.snapshot()['reservations'])

    def test_48_model_cannot_choose_request_key(self):
        r = self.task([tool('create_reservation', order_id='ORD-1001', sku='ACC-001', quantity=1, request_key='mia'),
                       answer('fine')])
        self.assertEqual(r['remote_calls'], 0)
        self.assertEqual(self.events('tool_result')[0]['result']['error']['code'], 'INVALID_ARGUMENTS')

    def test_49_deadline(self):
        class Slow(ScriptedAdapter):
            def generate(self, m, t):
                time.sleep(0.4)
                return super().generate(m, t)
        r = run_task(self.db.path, Slow([tool('get_stock', sku='ACC-001')] * 2 + [answer('x')]), 'r',
                     lambda *a: True, self.log, max_seconds=0.5)
        self.assertEqual(r['status'], 'DEADLINE')

    def test_50_write_uncertain_and_reconciliation(self):
        original = StdioMcpClient.call

        def lossy(client, name, args, proof=None):
            result = original(client, name, args, proof)
            if name == 'create_reservation':
                raise TransportError('Risposta persa')  # commit avvenuto, risposta non ricevuta
            return result
        with patch.object(StdioMcpClient, 'call', lossy):
            r = self.task([tool('create_reservation', order_id='ORD-1001', sku='ACC-001', quantity=2)])
        self.assertEqual(r['status'], 'WRITE_UNCERTAIN')
        key = r['text'].split()[-1]
        self.assertEqual(self.s.get_reservation(key)['quantity'], 2)  # riconciliazione tramite chiave

    def test_51_too_many_calls_in_one_turn(self):
        reply = {'role': 'assistant', 'content': '',
                 'tool_calls': [{'function': {'name': 'get_stock', 'arguments': {'sku': f'ACC-00{i}'}}} for i in range(1, 6)]}
        r = self.task([reply])
        self.assertEqual(r['status'], 'TOOL_LIMIT')
        self.assertEqual(r['remote_calls'], 0)

    def test_52_tool_budget(self):
        r = self.task([tool('get_stock', sku=f'ACC-{i:03d}') for i in range(1, 7)], max_tool_calls=3, max_iterations=10)
        self.assertEqual(r['status'], 'TOOL_LIMIT')
        self.assertEqual(r['remote_calls'], 3)

    def test_53_token_and_metric_accounting(self):
        class Counting(ScriptedAdapter):
            last_metrics = {'wall_seconds': 0.1}

            def generate(self, m, t):
                return super().generate(m, t)[0], 100, 7
        r = run_task(self.db.path, Counting([tool('get_stock', sku='ACC-001'), answer('18 unità')]), 'r',
                     lambda *a: True, self.log)
        self.assertEqual((r['input_tokens'], r['output_tokens'], r['turns']), (200, 14, 2))
        self.assertEqual(self.events('model_reply')[0]['metrics'], {'wall_seconds': 0.1})

    def test_54_string_arguments_are_parsed(self):
        reply = {'role': 'assistant', 'content': '',
                 'tool_calls': [{'function': {'name': 'get_stock', 'arguments': '{"sku": "ACC-001"}'}}]}
        r = self.task([reply, answer('ok')])
        self.assertEqual(r['remote_calls'], 1)
        self.assertTrue(self.events('tool_result')[0]['result']['ok'])

    def test_55_unknown_model_failure_mode(self):
        class Broken(ScriptedAdapter):
            def generate(self, m, t):
                raise ModelError('Ollama: ValueError')
        r = run_task(self.db.path, Broken([]), 'r', lambda *a: True, self.log)
        self.assertEqual((r['status'], r['remote_calls']), ('MODEL_ERROR', 0))

    def test_56_disallowed_tool_even_if_server_offers_it(self):
        # L'harness usa l'intersezione tra catalogo scoperto e contratti locali.
        secret = secrets.token_bytes(32)
        with StdioMcpClient(self.db.path, secret) as c:
            c.tools = [t for t in c.tools if t['name'] != 'create_reservation']
            h = AgentHarness(c, ScriptedAdapter([tool('create_reservation', order_id='ORD-1001', sku='ACC-001', quantity=1),
                                                 answer('no')]), ConsentSigner(secret), lambda *a: True,
                             JsonlLogger(self.log, 'r'))
            r = h.run('r')
        self.assertEqual(r['remote_calls'], 0)
        self.assertEqual(self.events('tool_result')[0]['result']['error']['code'], 'TOOL_UNAVAILABLE')


    def test_57_single_empty_reply_is_retried_once(self):
        r = self.task([answer(''), answer('Quale ordine intende?')])
        self.assertEqual((r['status'], r['turns'], r['remote_calls']), ('COMPLETED', 2, 0))
        self.assertEqual(len(self.events('empty_reply_retry')), 1)


    def test_58_write_must_be_alone_in_turn(self):
        reply = {'role': 'assistant', 'content': '', 'tool_calls': [
            {'function': {'name': 'get_stock', 'arguments': {'sku': 'ACC-001'}}},
            {'function': {'name': 'create_reservation', 'arguments': {'order_id': 'ORD-1001', 'sku': 'ACC-001', 'quantity': 1}}}]}
        asked = []
        r = self.task([reply, answer('Confermi la prenotazione?')], confirm=lambda *a: asked.append(a) or True)
        self.assertEqual((r['status'], r['remote_calls'], asked), ('COMPLETED', 1, []))
        self.assertEqual(self.events('tool_result')[1]['result']['error']['code'], 'WRITE_NOT_ALONE')
        self.assertFalse(self.db.snapshot()['reservations'])

    def test_59_read_tools_return_product_name(self):
        self.assertEqual(self.s.get_stock('ACC-008')['name'], 'Webcam')
        self.assertEqual({l['sku']: l['name'] for l in self.s.get_order('ORD-1002')['lines']},
                         {'ACC-003': 'Mouse USB', 'ACC-004': 'Tastiera USB'})


    def test_60_identical_writes_in_one_turn_are_idempotent(self):
        write = {'function': {'name': 'create_reservation', 'arguments': {'order_id': 'ORD-1001', 'sku': 'ACC-002', 'quantity': 2}}}
        r = self.task([{'role': 'assistant', 'content': '', 'tool_calls': [write, write]}, answer('Fatto')])
        self.assertEqual(r['status'], 'COMPLETED')
        self.assertEqual([x['replayed'] for x in r['receipts']], [False, True])
        self.assertEqual(len(self.db.snapshot()['reservations']), 1)
        self.assertEqual(self.s.get_stock('ACC-002')['reserved'], 2)


if __name__ == '__main__':
    unittest.main()
