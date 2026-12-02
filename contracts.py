from jsonschema import Draft202012Validator

def obj(props, optional=()):return {'type':'object','properties':props,'required':[k for k in props if k not in optional],'additionalProperties':False}
SKU={'type':'string','pattern':'^ACC-[0-9]{3}$'}; ORDER={'type':'string','pattern':'^ORD-[0-9]{4}$'}; KEY={'type':'string','minLength':1,'maxLength':100}; TEXT={'type':'string'}; NUM={'type':'integer','minimum':0}; Q={'type':'integer','minimum':1,'maximum':100}
PROD=obj(dict(sku=SKU,name=TEXT,description=TEXT,unit_price_cents=NUM)); LINE=obj(dict(order_id=ORDER,sku=SKU,requested_qty=NUM,fulfilled_qty=NUM,remaining=NUM)); RES=dict(reservation_id={'type':'integer','minimum':1},order_id=ORDER,sku=SKU,quantity=Q,request_key=KEY,created_at=TEXT)
def envelope(data):return {'oneOf':[obj({'ok':{'const':True},'data':data,'error':{'type':'null'}}),obj({'ok':{'const':False},'data':{'type':'null'},'error':obj(dict(code=TEXT,message=TEXT,retryable={'type':'boolean'}))})]}
SPECS={
 'search_products':('Cerca prodotti per nome o SKU',obj({'query':{'type':'string','minLength':2,'maxLength':80},'limit':{'type':'integer','minimum':1,'maximum':10}},('limit',)),obj({'products':{'type':'array','items':PROD,'maxItems':10}})),
 'get_stock':('Leggi disponibilità di uno SKU',obj({'sku':SKU}),obj(dict(sku=SKU,on_hand=NUM,reserved=NUM,available=NUM))),
 'get_order':('Leggi ordine e residui',obj({'order_id':ORDER}),obj(dict(order_id=ORDER,customer_code=TEXT,status={'enum':['open','closed','cancelled']},lines={'type':'array','items':LINE}))),
 'create_reservation':('Prenota scorte dopo conferma umana',obj(dict(order_id=ORDER,sku=SKU,quantity=Q,request_key=KEY)),obj(RES|{'replayed':{'type':'boolean'}})),
 'get_reservation':('Verifica prenotazione tramite chiave',obj({'request_key':KEY}),obj(RES))}
WRITE='create_reservation'
TOOLS=[dict(name=k,description=v[0],inputSchema=v[1],outputSchema=envelope(v[2]),annotations={'readOnlyHint':k!=WRITE,'destructiveHint':False,'idempotentHint':k==WRITE,'openWorldHint':False}) for k,v in SPECS.items()]
MODEL_WRITE=obj(dict(order_id=ORDER,sku=SKU,quantity=Q))
def validate(schema,data):Draft202012Validator(schema).validate(data)
def success(data):return {'ok':True,'data':data,'error':None}
def failure(code,message,retryable=False):return {'ok':False,'data':None,'error':dict(code=code,message=message,retryable=retryable)}
