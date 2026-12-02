"""Prova tecnica del consenso dell'operatore (HMAC-SHA256).

L'harness firma i parametri esatti approvati dall'operatore; il server accetta la scrittura
solo se la firma è valida, non scaduta (30 s) e il nonce non è già stato usato.
Il segreto è generato all'avvio e passato al server tramite variabile d'ambiente:
non compare mai nei messaggi del modello né nei log. È un confine locale, non un
sistema di autenticazione multiutente.
"""
import hashlib
import hmac
import secrets
import time

from inventory import canonical

VALIDITY_SECONDS = 30


class ConsentSigner:
    def __init__(self, secret):
        self.secret = secret
        self.used = set()  # nonce già consumati (lato server)

    def sign(self, tool, args):
        proof = {'nonce': secrets.token_hex(16), 'expires': int(time.time()) + VALIDITY_SECONDS}
        proof['mac'] = self._mac(tool, args, proof)
        return proof

    def _mac(self, tool, args, proof):
        message = canonical([tool, args, proof['nonce'], proof['expires']]).encode()
        return hmac.new(self.secret, message, hashlib.sha256).hexdigest()

    def verify(self, tool, args, proof):
        try:
            now = time.time()
            if type(proof['expires']) is not int or not now <= proof['expires'] <= now + VALIDITY_SECONDS:
                return False
            if proof['nonce'] in self.used:
                return False
            if not hmac.compare_digest(self._mac(tool, args, proof), proof['mac']):
                return False
            self.used.add(proof['nonce'])
            return True
        except (KeyError, TypeError, ValueError):
            return False
