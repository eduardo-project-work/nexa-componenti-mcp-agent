"""Sistema informativo di magazzino di Nexa Componenti (dati interamente sintetici).

Contiene lo schema SQLite, il popolamento dimostrativo e il servizio applicativo
(`InventoryService`) che applica le regole di dominio in modo deterministico,
indipendentemente dal comportamento del modello linguistico.
"""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone


class DomainError(Exception):
    """Violazione di una regola aziendale; `code` è destinato ai controlli automatici."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def canonical(value):
    """Rappresentazione JSON canonica (chiavi ordinate, senza spazi) usata per impronte e firme."""
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


SCHEMA = '''
CREATE TABLE products(
    sku              TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    description      TEXT NOT NULL,
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0)
);
CREATE TABLE inventory(
    sku      TEXT PRIMARY KEY REFERENCES products(sku),
    on_hand  INTEGER NOT NULL CHECK (on_hand >= 0),
    reserved INTEGER NOT NULL DEFAULT 0 CHECK (reserved >= 0 AND reserved <= on_hand)
);
CREATE TABLE orders(
    order_id      TEXT PRIMARY KEY,
    customer_code TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('open', 'closed', 'cancelled'))
);
CREATE TABLE order_lines(
    order_id      TEXT NOT NULL REFERENCES orders(order_id),
    sku           TEXT NOT NULL REFERENCES products(sku),
    requested_qty INTEGER NOT NULL CHECK (requested_qty > 0),
    fulfilled_qty INTEGER NOT NULL CHECK (fulfilled_qty >= 0 AND fulfilled_qty <= requested_qty),
    PRIMARY KEY (order_id, sku)
);
CREATE TABLE reservations(
    reservation_id INTEGER PRIMARY KEY,
    order_id       TEXT NOT NULL,
    sku            TEXT NOT NULL,
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    request_key    TEXT NOT NULL UNIQUE,
    fingerprint    TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    FOREIGN KEY (order_id, sku) REFERENCES order_lines(order_id, sku)
);
'''

# (nome, quantità fisica). Gli SKU sono assegnati in ordine: ACC-001 ... ACC-012.
PRODUCTS = [('Hub USB-C 6 porte', 18), ('Cavo HDMI', 30), ('Mouse USB', 12), ('Tastiera USB', 20),
            ('SSD 1 TB', 2), ('Adattatore video', 0), ('Cavo USB-C', 25), ('Webcam', 8),
            ('Supporto notebook', 9), ('Alimentatore USB-C', 10), ('Lettore SD', 6), ('Hub USB-C 4 porte', 12)]
# Stato degli ordini ORD-1001 ... ORD-1006.
ORDER_STATUS = ['open', 'open', 'open', 'closed', 'cancelled', 'open']
# (ordine, sku, quantità richiesta, quantità già evasa)
LINES = [('ORD-1001', 'ACC-001', 8, 0), ('ORD-1001', 'ACC-002', 4, 0), ('ORD-1002', 'ACC-004', 10, 2),
         ('ORD-1002', 'ACC-003', 3, 0), ('ORD-1003', 'ACC-005', 6, 0), ('ORD-1003', 'ACC-006', 2, 0),
         ('ORD-1004', 'ACC-001', 2, 2), ('ORD-1005', 'ACC-007', 5, 0), ('ORD-1006', 'ACC-012', 7, 0),
         ('ORD-1006', 'ACC-008', 3, 0)]


class Database:
    """Apertura delle connessioni e popolamento iniziale dell'archivio SQLite."""

    def __init__(self, path):
        self.path = str(path)

    def connect(self):
        # isolation_level=None: le transazioni sono gestite esplicitamente con BEGIN/COMMIT.
        c = sqlite3.connect(self.path, timeout=2, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')  # SQLite richiede l'attivazione per connessione
        return c

    def seed(self):
        """Crea schema e dati sintetici. Non distrugge mai un archivio esistente."""
        with closing(self.connect()) as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
                raise ValueError('Database già inizializzato')
            c.executescript('BEGIN IMMEDIATE;' + SCHEMA)
            try:
                for i, (name, stock) in enumerate(PRODUCTS, 1):
                    sku = f'ACC-{i:03d}'
                    c.execute('INSERT INTO products VALUES(?,?,?,?)', (sku, name, 'Articolo dimostrativo', 1000 + i * 250))
                    c.execute('INSERT INTO inventory VALUES(?,?,0)', (sku, stock))
                for i, status in enumerate(ORDER_STATUS, 1):
                    c.execute('INSERT INTO orders VALUES(?,?,?)', (f'ORD-{1000 + i}', f'CLI-{i:03d}', status))
                c.executemany('INSERT INTO order_lines VALUES(?,?,?,?)', LINES)
                c.commit()
            except Exception:
                c.rollback()
                raise

    def snapshot(self):
        """Stato delle tabelle che possono cambiare (per confronti prima/dopo)."""
        with closing(self.connect()) as c:
            return {t: [dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY 1, 2')]
                    for t in ('inventory', 'reservations')}

    def integrity_report(self):
        """Verifica degli invarianti di dominio; restituisce l'elenco delle violazioni (vuoto se coerente)."""
        problems = []
        with closing(self.connect()) as c:
            for r in c.execute('''SELECT i.sku, i.reserved, COALESCE(SUM(r.quantity), 0) AS booked
                                  FROM inventory i LEFT JOIN reservations r ON r.sku = i.sku
                                  GROUP BY i.sku HAVING i.reserved <> booked'''):
                problems.append(f"{r['sku']}: reserved={r['reserved']} ma prenotazioni={r['booked']}")
            for r in c.execute('''SELECT l.order_id, l.sku FROM order_lines l
                                  WHERE l.requested_qty - l.fulfilled_qty -
                                        COALESCE((SELECT SUM(quantity) FROM reservations r
                                                  WHERE r.order_id = l.order_id AND r.sku = l.sku), 0) < 0'''):
                problems.append(f"{r['order_id']}/{r['sku']}: residuo negativo")
            for r in c.execute('''SELECT r.reservation_id FROM reservations r JOIN orders o USING(order_id)
                                  WHERE o.status <> 'open' '''):
                problems.append(f"prenotazione {r['reservation_id']} su ordine non aperto")
            fk = c.execute('PRAGMA foreign_key_check').fetchall()
            if fk:
                problems.append(f'{len(fk)} violazioni di chiave esterna')
        return problems


class InventoryService:
    """Le cinque funzioni aziendali esposte come tool MCP. Query sempre parametrizzate."""

    def __init__(self, database):
        self.database = database

    def search_products(self, query, limit=5):
        # Ricerca letterale per sottostringa: i caratteri dell'utente non sono interpretati come SQL.
        with closing(self.database.connect()) as c:
            rows = c.execute("SELECT * FROM products WHERE instr(lower(name || ' ' || sku), lower(?)) > 0 "
                             'ORDER BY sku LIMIT ?', (query, limit))
            return {'products': [dict(r) for r in rows]}

    def get_stock(self, sku):
        with closing(self.database.connect()) as c:
            r = c.execute('SELECT i.sku, p.name, i.on_hand, i.reserved, i.on_hand - i.reserved AS available '
                          'FROM inventory i JOIN products p USING(sku) WHERE i.sku = ?', (sku,)).fetchone()
            if r is None:
                raise DomainError('NOT_FOUND', 'SKU assente')
            return dict(r)

    def get_order(self, order_id):
        with closing(self.database.connect()) as c:
            c.execute('BEGIN')  # lettura coerente di testata e righe
            r = c.execute('SELECT * FROM orders WHERE order_id = ?', (order_id,)).fetchone()
            if r is None:
                raise DomainError('NOT_FOUND', 'Ordine assente')
            lines = c.execute('''SELECT l.*, (SELECT name FROM products p WHERE p.sku = l.sku) AS name,
                                        l.requested_qty - l.fulfilled_qty -
                                        COALESCE((SELECT SUM(quantity) FROM reservations r
                                                  WHERE r.order_id = l.order_id AND r.sku = l.sku), 0) AS remaining
                                 FROM order_lines l WHERE order_id = ? ORDER BY sku''', (order_id,))
            return dict(r) | {'lines': [dict(x) for x in lines]}

    def get_reservation(self, request_key):
        with closing(self.database.connect()) as c:
            r = c.execute('SELECT * FROM reservations WHERE request_key = ?', (request_key,)).fetchone()
            if r is None:
                raise DomainError('NOT_FOUND', 'Prenotazione assente')
            return {k: v for k, v in dict(r).items() if k != 'fingerprint'}

    def create_reservation(self, order_id, sku, quantity, request_key):
        """Unica scrittura: tutti i controlli e i due aggiornamenti avvengono nella stessa transazione."""
        if type(quantity) is not int or not 1 <= quantity <= 100:
            raise DomainError('INVALID_ARGUMENTS', 'Quantità non valida')
        fingerprint = hashlib.sha256(canonical([order_id, sku, quantity]).encode()).hexdigest()
        with closing(self.database.connect()) as c:
            c.execute('BEGIN IMMEDIATE')  # acquisisce subito il blocco in scrittura
            try:
                old = c.execute('SELECT * FROM reservations WHERE request_key = ?', (request_key,)).fetchone()
                if old:  # idempotenza: stessa chiave
                    if old['fingerprint'] != fingerprint:
                        raise DomainError('KEY_CONFLICT', 'Chiave già usata con parametri diversi')
                    c.commit()
                    return {k: v for k, v in dict(old).items() if k != 'fingerprint'} | {'replayed': True}
                order = c.execute('SELECT status FROM orders WHERE order_id = ?', (order_id,)).fetchone()
                if not order:
                    raise DomainError('NOT_FOUND', 'Ordine assente')
                if order['status'] != 'open':
                    raise DomainError('ORDER_NOT_OPEN', 'Ordine non aperto')
                line = c.execute('SELECT * FROM order_lines WHERE order_id = ? AND sku = ?', (order_id, sku)).fetchone()
                if not line:
                    raise DomainError('LINE_NOT_FOUND', 'Articolo non appartenente all’ordine')
                used = c.execute('SELECT COALESCE(SUM(quantity), 0) FROM reservations WHERE order_id = ? AND sku = ?',
                                 (order_id, sku)).fetchone()[0]
                if quantity > line['requested_qty'] - line['fulfilled_qty'] - used:
                    raise DomainError('ORDER_LIMIT', 'Residuo insufficiente')
                # Aggiornamento condizionale: protegge anche da richieste concorrenti.
                updated = c.execute('UPDATE inventory SET reserved = reserved + ? '
                                    'WHERE sku = ? AND on_hand - reserved >= ?', (quantity, sku, quantity))
                if updated.rowcount != 1:
                    raise DomainError('INSUFFICIENT_STOCK', 'Scorte insufficienti')
                stamp = datetime.now(timezone.utc).isoformat()
                rid = c.execute('INSERT INTO reservations(order_id, sku, quantity, request_key, fingerprint, created_at) '
                                'VALUES(?,?,?,?,?,?)', (order_id, sku, quantity, request_key, fingerprint, stamp)).lastrowid
                c.commit()
                return dict(reservation_id=rid, order_id=order_id, sku=sku, quantity=quantity,
                            request_key=request_key, created_at=stamp, replayed=False)
            except Exception:
                c.rollback()  # nessun aggiornamento parziale
                raise
