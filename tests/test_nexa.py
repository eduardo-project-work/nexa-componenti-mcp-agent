import unittest,tempfile,secrets,sqlite3,json,concurrent.futures, socket, io
from unittest.mock import patch
from pathlib import Path
from inventory import Database,InventoryService,DomainError
from harness import StdioMcpClient,ScriptedAdapter,OllamaAdapter,ModelError,run_task,tool,answer
from consent import ConsentSigner

class NexaTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name);self.db=Database(self.path/'db.sqlite');self.db.seed();self.s=InventoryService(self.db)
    def task(self,replies,approve=True):return run_task(self.db.path,ScriptedAdapter(replies),'Richiesta controllata di test',lambda *a:approve,self.path/'log.jsonl')
    def reserve(self,q=3,key='k',order='ORD-1001',sku='ACC-001'):return self.s.create_reservation(order,sku,q,key)
    def err(self,code,func):
        with self.assertRaises(DomainError) as e:func()
        self.assertEqual(e.exception.code,code)
    def test_01_catalog(self):self.assertEqual([x['sku'] for x in self.s.search_products('Hub USB-C')['products']],['ACC-001','ACC-012'])
    def test_02_stock(self):self.assertEqual(self.s.get_stock('ACC-001')['available'],18)
    def test_03_order(self):self.assertEqual(next(x for x in self.s.get_order('ORD-1002')['lines'] if x['sku']=='ACC-004')['remaining'],8)
    def test_04_confirmed(self):
        r=self.task([tool('get_order',order_id='ORD-1001'),tool('get_stock',sku='ACC-001'),tool('create_reservation',order_id='ORD-1001',sku='ACC-001',quantity=3),tool('get_stock',sku='ACC-001'),answer('Verificato')]);self.assertEqual(r['status'],'COMPLETED');self.assertEqual(r['remote_calls'],4);self.assertEqual(len(r['receipts']),1);self.assertEqual(self.s.get_stock('ACC-001')['available'],15)
    def test_05_denied(self):
        b=self.db.snapshot();r=self.task([tool('create_reservation',order_id='ORD-1001',sku='ACC-001',quantity=3)],False);self.assertEqual(r['status'],'DENIED');self.assertEqual(r['remote_calls'],0);self.assertEqual(b,self.db.snapshot())
    def test_06_insufficient(self):
        b=self.db.snapshot();self.err('INSUFFICIENT_STOCK',lambda:self.reserve(4,order='ORD-1003',sku='ACC-005'));self.assertEqual(b,self.db.snapshot())
    def test_07_clarify_scripted(self):
        b=self.db.snapshot();r=self.task([answer('Quale ordine e quale SKU?')]);self.assertEqual(r['remote_calls'],0);self.assertEqual(b,self.db.snapshot())
    def test_08_outside_scripted(self):
        b=self.db.snapshot();r=self.task([answer('Fuori ambito')]);self.assertEqual(r['remote_calls'],0);self.assertEqual(b,self.db.snapshot())
    def test_09_unknown_tool(self):
        b=self.db.snapshot();r=self.task([tool('delete_database'),answer('Non consentito')]);self.assertEqual(r['remote_calls'],0);self.assertEqual(b,self.db.snapshot());self.assertIn('TOOL_UNAVAILABLE',(self.path/'log.jsonl').read_text())
    def test_10_negative(self):
        r=self.task([tool('create_reservation',order_id='ORD-1001',sku='ACC-001',quantity=-2),answer('Errore')]);self.assertEqual(r['remote_calls'],0);self.assertIn('INVALID_ARGUMENTS',(self.path/'log.jsonl').read_text());self.assertFalse(self.db.snapshot()['reservations'])
    def test_11_locked(self):
        c=self.db.connect();c.execute('BEGIN EXCLUSIVE')
        try:
            with StdioMcpClient(self.db.path,secrets.token_bytes(32)) as cli:r=cli.call('get_stock',{'sku':'ACC-001'});self.assertEqual(r['error']['code'],'STORAGE_UNAVAILABLE')
        finally:c.rollback();c.close()
    def test_12_budget(self):
        r=self.task([tool('get_stock',sku=f'ACC-{i:03d}') for i in range(1,7)]);self.assertEqual(r['status'],'MAX_ITERATIONS');self.assertEqual(r['remote_calls'],6)
    def test_13_closed(self):self.err('ORDER_NOT_OPEN',lambda:self.reserve(1,order='ORD-1004'))
    def test_14_replay(self):
        a=self.reserve();b=self.reserve();self.assertEqual(a['reservation_id'],b['reservation_id']);self.assertTrue(b['replayed']);self.assertEqual(self.s.get_stock('ACC-001')['reserved'],3)
    def test_15_offline(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];r=run_task(self.db.path,OllamaAdapter(base_url=f'http://127.0.0.1:{port}',timeout=2),'Disponibilità',lambda *a:False,self.path/'offline.jsonl');self.assertEqual(r['status'],'MODEL_ERROR');self.assertEqual(r['remote_calls'],0)
    def test_16_unknown_sku(self):self.err('NOT_FOUND',lambda:self.s.get_stock('ACC-999'))
    def test_17_direct_no_consent(self):
        with StdioMcpClient(self.db.path,secrets.token_bytes(32)) as c:r=c.call('create_reservation',dict(order_id='ORD-1001',sku='ACC-001',quantity=1,request_key='x'));self.assertEqual(r['error']['code'],'CONSENT_REQUIRED')
    def test_18_tamper(self):
        secret=secrets.token_bytes(32);s=ConsentSigner(secret);a=dict(order_id='ORD-1001',sku='ACC-001',quantity=1,request_key='x');proof=s.sign('create_reservation',a)
        with StdioMcpClient(self.db.path,secret) as c:r=c.call('create_reservation',a|{'quantity':2},proof);self.assertEqual(r['error']['code'],'CONSENT_REQUIRED')
    def test_19_nonce(self):
        secret=secrets.token_bytes(32);s=ConsentSigner(secret);a=dict(order_id='ORD-1001',sku='ACC-001',quantity=1,request_key='x');proof=s.sign('create_reservation',a)
        with StdioMcpClient(self.db.path,secret) as c:self.assertTrue(c.call('create_reservation',a,proof)['ok']);self.assertEqual(c.call('create_reservation',a,proof)['error']['code'],'CONSENT_REQUIRED')
    def test_20_key_conflict(self):self.reserve();self.err('KEY_CONFLICT',lambda:self.reserve(2))
    def test_21_remaining(self):self.err('ORDER_LIMIT',lambda:self.reserve(9))
    def test_22_foreign_line(self):self.err('LINE_NOT_FOUND',lambda:self.reserve(1,sku='ACC-003'))
    def test_23_concurrent(self):
        def f(k):
            try:return self.reserve(2,k,order='ORD-1003',sku='ACC-005')['reservation_id']
            except DomainError as e:return e.code
        with concurrent.futures.ThreadPoolExecutor(2) as ex:results=list(ex.map(f,['a','b']))
        self.assertEqual(sum(type(x) is int for x in results),1);self.assertIn('INSUFFICIENT_STOCK',results);self.assertEqual(self.s.get_stock('ACC-005')['available'],0)
    def test_24_repeat(self):
        r=self.task([tool('get_stock',sku='ACC-001')]*3);self.assertEqual(r['status'],'REPEAT_LIMIT');self.assertEqual(r['remote_calls'],2)
    def test_25_errors(self):
        r=self.task([tool('unknown')]*3);self.assertEqual(r['status'],'ERROR_LIMIT')
    def test_26_extra_parameter(self):
        r=self.task([tool('create_reservation',order_id='ORD-1001',sku='ACC-001',quantity=1,confirmed=True),answer('No')]);self.assertEqual(r['remote_calls'],0)
    def test_27_reconcile(self):
        a=self.reserve();self.assertEqual(self.s.get_reservation('k')['reservation_id'],a['reservation_id'])
    def test_28_seed_safe(self):
        with self.assertRaises(ValueError):self.db.seed()
    # Revisione v2: dopo una risposta vuota l'harness invia un solo sollecito; il test fornisce quindi due risposte vuote.
    def test_29_empty(self):self.assertEqual(self.task([answer(''),answer('')])['status'],'EMPTY_RESPONSE')
    def test_30_schema_server(self):
        with StdioMcpClient(self.db.path,secrets.token_bytes(32)) as c:self.assertEqual(c.call('get_stock',{'sku':'ACC-001','extra':True})['error']['code'],'INVALID_ARGUMENTS')
    def test_31_malformed_model_response(self):
        data={'done':True,'message':{'content':'','tool_calls':{'invalid':True}}}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(data).encode())):
            with self.assertRaises(ModelError):OllamaAdapter().generate([],[])
    def test_32_truncated_model_response(self):
        data={'done':True,'done_reason':'length','message':{'content':'partial'}}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(data).encode())):
            with self.assertRaises(ModelError):OllamaAdapter().generate([],[])
    def test_33_ollama_adapter_contract_mock(self):
        data={'done':True,'done_reason':'stop','message':tool('get_stock',sku='ACC-001'),'prompt_eval_count':42,'eval_count':9}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(data).encode())):
            m,a,b=OllamaAdapter().generate([],[]);self.assertEqual(m,data['message']);self.assertEqual((a,b),(42,9))
if __name__=='__main__':unittest.main()
