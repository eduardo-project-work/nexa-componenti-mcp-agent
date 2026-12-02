"""Contratti dei cinque tool (JSON Schema draft 2020-12).

`SPECS` associa a ogni tool: descrizione, schema di ingresso, schema dei dati di uscita.
`TOOLS` è il catalogo pubblicato dal server con `tools/list`.
`MODEL_WRITE` è lo schema di scrittura mostrato al modello: non contiene `request_key`,
che viene calcolata dall'harness e non può essere scelta dal modello.
"""
from jsonschema import Draft202012Validator


def obj(props, optional=()):
    """Oggetto con proprietà obbligatorie (salvo `optional`) e senza proprietà aggiuntive."""
    return {'type': 'object', 'properties': props,
            'required': [k for k in props if k not in optional], 'additionalProperties': False}


SKU = {'type': 'string', 'pattern': '^ACC-[0-9]{3}$'}
ORDER = {'type': 'string', 'pattern': '^ORD-[0-9]{4}$'}
KEY = {'type': 'string', 'minLength': 1, 'maxLength': 100}
TEXT = {'type': 'string'}
NUM = {'type': 'integer', 'minimum': 0}
QTY = {'type': 'integer', 'minimum': 1, 'maximum': 100}

PRODUCT = obj(dict(sku=SKU, name=TEXT, description=TEXT, unit_price_cents=NUM))
LINE = obj(dict(order_id=ORDER, sku=SKU, name=TEXT, requested_qty=NUM, fulfilled_qty=NUM, remaining=NUM))
RESERVATION = dict(reservation_id={'type': 'integer', 'minimum': 1}, order_id=ORDER, sku=SKU,
                   quantity=QTY, request_key=KEY, created_at=TEXT)


def envelope(data):
    """Involucro comune {ok, data, error}. La radice è `type: object`, come richiesto da MCP per outputSchema."""
    error = obj(dict(code=TEXT, message=TEXT, retryable={'type': 'boolean'}))
    return {'type': 'object',
            'oneOf': [obj({'ok': {'const': True}, 'data': data, 'error': {'type': 'null'}}),
                      obj({'ok': {'const': False}, 'data': {'type': 'null'}, 'error': error})]}


SPECS = {
    'search_products': ('Cerca prodotti nel catalogo per nome, parte del nome (es. "hub", "cavo HDMI") o SKU. '
                        'Usalo per trovare lo SKU quando l’utente indica un prodotto per nome. Se restituisce più '
                        'prodotti, non sceglierne uno arbitrariamente.',
                        obj({'query': {'type': 'string', 'minLength': 2, 'maxLength': 80},
                             'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10}}, ('limit',)),
                        obj({'products': {'type': 'array', 'items': PRODUCT, 'maxItems': 10}})),
    'get_stock': ('Restituisce quantità fisica (on_hand), riservata (reserved) e disponibile (available) di uno '
                  'SKU nel formato ACC-NNN (es. ACC-001).',
                  obj({'sku': SKU}),
                  obj(dict(sku=SKU, name=TEXT, on_hand=NUM, reserved=NUM, available=NUM))),
    'get_order': ('Restituisce stato e righe di un ordine. order_id ha formato ORD-NNNN: "ordine 1002" '
                  'corrisponde a ORD-1002. remaining è la quantità ancora da evadere e prenotabile.',
                  obj({'order_id': ORDER}),
                  obj(dict(order_id=ORDER, customer_code=TEXT, status={'enum': ['open', 'closed', 'cancelled']},
                           lines={'type': 'array', 'items': LINE}))),
    'create_reservation': ('Propone la prenotazione di una quantità intera positiva (1-100) di uno SKU per una riga '
                           'di un ordine aperto. L’operatore deve confermare. Usa la quantità esattamente come '
                           'indicata dall’utente; se è negativa o zero non chiamare questo tool.',
                           obj(dict(order_id=ORDER, sku=SKU, quantity=QTY, request_key=KEY)),
                           obj(RESERVATION | {'replayed': {'type': 'boolean'}})),
    'get_reservation': ('Verifica una prenotazione esistente tramite la sua request_key.',
                        obj({'request_key': KEY}),
                        obj(RESERVATION)),
}
WRITE = 'create_reservation'
TITLES = {'search_products': 'Ricerca prodotti', 'get_stock': 'Disponibilità articolo', 'get_order': 'Dettaglio ordine',
          'create_reservation': 'Prenotazione scorte', 'get_reservation': 'Verifica prenotazione'}

TOOLS = [dict(name=name, title=TITLES[name], description=desc, inputSchema=inp, outputSchema=envelope(out),
              annotations={'title': TITLES[name], 'readOnlyHint': name != WRITE, 'destructiveHint': False,
                           'idempotentHint': name == WRITE, 'openWorldHint': False})
         for name, (desc, inp, out) in SPECS.items()]

MODEL_WRITE = obj(dict(order_id=ORDER, sku=SKU, quantity=QTY))


def validate(schema, data):
    Draft202012Validator(schema).validate(data)


def success(data):
    return {'ok': True, 'data': data, 'error': None}


def failure(code, message, retryable=False):
    return {'ok': False, 'data': None, 'error': dict(code=code, message=message, retryable=retryable)}
