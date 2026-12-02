import argparse,json
from inventory import Database
from harness import OllamaAdapter,ScriptedAdapter,run_task,tool,answer
p=argparse.ArgumentParser(description='Nexa – assistente locale');p.add_argument('--db',default='nexa.sqlite');s=p.add_subparsers(dest='cmd',required=True);s.add_parser('init');s.add_parser('demo');a=s.add_parser('ask');a.add_argument('request');a.add_argument('--model',default='qwen2.5:7b');a.add_argument('--url',default='http://127.0.0.1:11434');args=p.parse_args()
if args.cmd=='init':Database(args.db).seed();print('Dati sintetici inizializzati')
else:
    def confirm(n,a):print('PROPOSTA DA CONFERMARE:',n,json.dumps(a,ensure_ascii=False));return input('Scrivere CONFERMO per autorizzare: ')=='CONFERMO'
    if args.cmd=='demo':
        print('DEMO DETERMINISTICA – nessun LLM');model=ScriptedAdapter([tool('get_order',order_id='ORD-1001'),tool('get_stock',sku='ACC-001'),tool('create_reservation',order_id='ORD-1001',sku='ACC-001',quantity=3),tool('get_stock',sku='ACC-001'),answer('Controllare le ricevute e i risultati nel log.')]);request='Verifica ORD-1001 e prenota 3 ACC-001'
    else:model=OllamaAdapter(args.model,args.url);request=args.request
    result=run_task(args.db,model,request,confirm,'evidence/session.jsonl');print(json.dumps(result,indent=2,ensure_ascii=False))
