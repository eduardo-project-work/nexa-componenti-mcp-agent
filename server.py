"""MCP 2025-11-25, local stdio tools profile."""
import argparse,sys,json,os,sqlite3
from jsonschema import ValidationError
from inventory import Database,InventoryService,DomainError
from contracts import TOOLS,SPECS,WRITE,validate,envelope,success,failure
from consent import ConsentSigner
VERSION='2025-11-25'
class ToolRegistry:
    def __init__(self,service,signer):self.service=service;self.signer=signer
    def call(self,params):
        name=params.get('name');args=params.get('arguments',{})
        if name not in SPECS:raise KeyError('Tool sconosciuto')
        try:
            validate(SPECS[name][1],args)
            if name==WRITE and not self.signer.verify(name,args,params.get('_meta',{}).get('nexa/consent',{})):raise DomainError('CONSENT_REQUIRED','Conferma assente o non valida')
            result=success(getattr(self.service,name)(**args))
        except ValidationError:result=failure('INVALID_ARGUMENTS','Parametri non conformi')
        except DomainError as e:result=failure(e.code,str(e))
        except sqlite3.Error:result=failure('STORAGE_UNAVAILABLE','Archivio non disponibile')
        validate(envelope(SPECS[name][2]),result)
        return {'content':[{'type':'text','text':json.dumps(result,ensure_ascii=False)}],'structuredContent':result,'isError':not result['ok']}
class JsonRpcServer:
    def __init__(self,registry):self.registry=registry;self.initialized=False;self.ready=False
    def dispatch(self,r):
        if not isinstance(r,dict):return self.error(None,-32600,'Invalid Request')
        rid=r.get('id');method=r.get('method');p=r.get('params',{})
        if r.get('jsonrpc')!='2.0' or not isinstance(method,str) or not isinstance(p,dict):return self.error(rid,-32600,'Invalid Request')
        if 'id' not in r:
            if method=='notifications/initialized' and self.initialized:self.ready=True
            return None
        try:
            if method=='initialize' and not self.initialized:
                self.initialized=True;result={'protocolVersion':VERSION,'capabilities':{'tools':{'listChanged':False}},'serverInfo':{'name':'nexa-inventory','version':'1.0.0'}}
            elif method=='ping':result={}
            elif not self.ready:return self.error(rid,-32600,'Not initialized')
            elif method=='tools/list':result={'tools':TOOLS}
            elif method=='tools/call':result=self.registry.call(p)
            else:return self.error(rid,-32601,'Method not found')
            return {'jsonrpc':'2.0','id':rid,'result':result}
        except (KeyError,TypeError,ValueError):return self.error(rid,-32602,'Invalid params')
    @staticmethod
    def error(rid,code,msg):return {'jsonrpc':'2.0','id':rid,'error':{'code':code,'message':msg}}
    def run(self):
        for line in sys.stdin:
            try:r=json.loads(line);response=self.dispatch(r)
            except json.JSONDecodeError:response=self.error(None,-32700,'Parse error')
            if response is not None:print(json.dumps(response,ensure_ascii=False),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);a=p.parse_args()
    secret=os.environ.get('NEXA_SECRET'); signer=ConsentSigner(bytes.fromhex(secret) if secret else os.urandom(32))
    JsonRpcServer(ToolRegistry(InventoryService(Database(a.db)),signer)).run()
