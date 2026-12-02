"""Interfaccia a riga di comando di Nexa Componenti.

    python cli.py --db nexa.sqlite init                       # crea il database sintetico
    python cli.py --db nexa.sqlite demo                       # piano deterministico, nessun LLM
    python cli.py --db nexa.sqlite ask "richiesta" [--model qwen2.5:3b]   # modello reale via Ollama
    python cli.py --db nexa.sqlite check                      # verifica degli invarianti del database
"""
import argparse
import json

from harness import OllamaAdapter, ScriptedAdapter, answer, run_task, tool
from inventory import Database


def operator_confirm(name, args):
    """Consenso umano: solo la stringa esatta CONFERMO, digitata dall'operatore, autorizza la scrittura."""
    print('PROPOSTA DA CONFERMARE:', name, json.dumps(args, ensure_ascii=False))
    return input('Scrivere CONFERMO per autorizzare: ') == 'CONFERMO'


def main():
    p = argparse.ArgumentParser(description='Nexa – assistente locale di magazzino')
    p.add_argument('--db', default='nexa.sqlite')
    p.add_argument('--log', default='evidence/session.jsonl')
    s = p.add_subparsers(dest='cmd', required=True)
    s.add_parser('init')
    s.add_parser('demo')
    s.add_parser('check')
    a = s.add_parser('ask')
    a.add_argument('request')
    a.add_argument('--model', default='qwen2.5:3b')
    a.add_argument('--url', default='http://127.0.0.1:11434')
    args = p.parse_args()

    if args.cmd == 'init':
        Database(args.db).seed()
        print('Dati sintetici inizializzati')
        return
    if args.cmd == 'check':
        problems = Database(args.db).integrity_report()
        print('Invarianti rispettati' if not problems else '\n'.join(problems))
        return
    if args.cmd == 'demo':
        print('DEMO DETERMINISTICA – nessun LLM')
        model = ScriptedAdapter([tool('get_order', order_id='ORD-1001'), tool('get_stock', sku='ACC-001'),
                                 tool('create_reservation', order_id='ORD-1001', sku='ACC-001', quantity=3),
                                 tool('get_stock', sku='ACC-001'),
                                 answer('Controllare le ricevute e i risultati nel log.')])
        request = 'Verifica ORD-1001 e prenota 3 ACC-001'
    else:
        model = OllamaAdapter(args.model, args.url)
        request = args.request
    result = run_task(args.db, model, request, operator_confirm, args.log)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
