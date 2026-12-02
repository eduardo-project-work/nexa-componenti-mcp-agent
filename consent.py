import hmac,hashlib,time,secrets
from inventory import canonical
class ConsentSigner:
    def __init__(self,secret):self.secret=secret;self.used=set()
    def sign(self,tool,args):
        p={'nonce':secrets.token_hex(16),'expires':int(time.time())+30}
        p['mac']=self._mac(tool,args,p);return p
    def _mac(self,tool,args,p):
        return hmac.new(self.secret,canonical([tool,args,p['nonce'],p['expires']]).encode(),hashlib.sha256).hexdigest()
    def verify(self,tool,args,p):
        try:
            if type(p['expires']) is not int or not time.time()<=p['expires']<=time.time()+30 or p['nonce'] in self.used:return False
            if not hmac.compare_digest(self._mac(tool,args,p),p['mac']):return False
            self.used.add(p['nonce']);return True
        except (KeyError,TypeError,ValueError):return False
