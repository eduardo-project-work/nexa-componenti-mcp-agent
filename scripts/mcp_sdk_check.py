"""Verifica indipendente del server con l'SDK Python ufficiale di MCP (pacchetto `mcp`).

L'SDK NON è una dipendenza del progetto: va installato in un ambiente separato, ad esempio
    python -m venv .venv-sdk && .venv-sdk/bin/pip install mcp
    .venv-sdk/bin/python scripts/mcp_sdk_check.py --python .venv/bin/python --out evidence/mcp/sdk_check.json

Il client dell'SDK avvia server.py su un database temporaneo, esegue l'handshake,
legge il catalogo e invoca i tool. Il risultato registra solo ciò che è stato osservato.
"""
import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parent.parent


def dump(x):
    return x.model_dump(mode='json', by_alias=True, exclude_none=True) if hasattr(x, 'model_dump') else x


async def check(python, db):
    params = StdioServerParameters(command=python, args=[str(ROOT / 'server.py'), '--db', db], cwd=str(ROOT))
    report = {'sdk': 'mcp (Python) ' + version('mcp'), 'checks': []}

    def record(name, ok, detail):
        report['checks'].append({'check': name, 'passed': bool(ok), 'detail': detail})

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            record('initialize', init.protocol_version == '2025-11-25',
                   {'protocolVersion': init.protocol_version, 'serverInfo': dump(init.server_info),
                    'capabilities': dump(init.capabilities)})
            tools = (await session.list_tools()).tools
            record('tools/list (validato dai modelli Pydantic dell’SDK)', len(tools) == 5,
                   [{'name': t.name, 'annotations': dump(t.annotations)} for t in tools])

            async def call(name, args):
                r = await session.call_tool(name, args)
                return {'isError': r.is_error, 'structuredContent': r.structured_content}

            r = await call('get_stock', {'sku': 'ACC-001'})
            record('tools/call get_stock', not r['isError'] and r['structuredContent']['data']['available'] == 18, r)
            r = await call('search_products', {'query': 'Hub USB-C'})
            record('tools/call search_products', [p['sku'] for p in r['structuredContent']['data']['products']] == ['ACC-001', 'ACC-012'], r)
            r = await call('get_order', {'order_id': 'ORD-1002'})
            record('tools/call get_order', not r['isError'], r)
            r = await call('get_stock', {'sku': 'ACC-999'})
            record('errore applicativo NOT_FOUND con isError=true', r['isError'] and r['structuredContent']['error']['code'] == 'NOT_FOUND', r)
            r = await call('create_reservation', {'order_id': 'ORD-1001', 'sku': 'ACC-001', 'quantity': 1, 'request_key': 'sdk'})
            record('scrittura senza consenso respinta', r['isError'] and r['structuredContent']['error']['code'] == 'CONSENT_REQUIRED', r)
            r = await call('get_stock', {'sku': 'ACC-001', 'extra': 1})
            record('argomenti non conformi respinti', r['isError'] and r['structuredContent']['error']['code'] == 'INVALID_ARGUMENTS', r)
            try:
                r = await call('drop_database', {})
                record('tool sconosciuto → errore', r['isError'], r)
            except Exception as e:  # l'SDK solleva l'errore JSON-RPC -32602
                record('tool sconosciuto → errore di protocollo', True, {'exception': type(e).__name__, 'message': str(e)[:200]})
            await session.send_ping()
            record('ping', True, {})
    report['all_passed'] = all(c['passed'] for c in report['checks'])
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--python', required=True, help='interprete del progetto (con jsonschema)')
    p.add_argument('--out', required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as t:
        db = str(Path(t) / 'sdk.sqlite')
        subprocess.run([a.python, str(ROOT / 'cli.py'), '--db', db, 'init'], check=True, capture_output=True)
        report = asyncio.run(check(a.python, db))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    for c in report['checks']:
        print('PASS' if c['passed'] else 'FAIL', c['check'])
    print('all_passed =', report['all_passed'])
    sys.exit(0 if report['all_passed'] else 1)


if __name__ == '__main__':
    main()
