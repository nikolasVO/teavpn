#!/usr/bin/env python3
"""Idempotent migration that preserves existing identities, balances and historical orders."""
import hashlib,json
from pathlib import Path
from datetime import datetime,timezone
from pymongo import MongoClient

NODES=[('tea-nl-main','31.130.128.100','Netherlands','NL','Amsterdam · Main'),('tea-nl','103.118.208.46','Netherlands','NL','Amsterdam'),('tea-de','185.47.174.145','Germany','DE','Germany'),('tea-ru1','201.24.50.167','Russia','RU','Russia · RU1'),('tea-ru2','201.24.61.175','Russia','RU','Russia · RU2'),('tea-ee','144.31.178.194','Estonia','EE','Estonia'),('tea-nl2','144.31.24.103','Netherlands','NL','Netherlands · NL2')]
BRIDGE_HASH='66b0fbba82204266f873efafb04089095e230d334bd382f02512455008c7ca8c'


def main():
    from decimal import Decimal,ROUND_HALF_UP
    credentials=json.loads(Path('/etc/teavpn/mongo-operator.json').read_text());db=MongoClient(credentials['uri'])[credentials['database']]
    now=datetime.now(timezone.utc).isoformat();users=list(db.users.find({}));identities={}
    for user in users:
        email=(user.get('email') or '').strip().lower();tg=str(user.get('telegram_id') or '')
        identity='email:'+email if email and '@' in email else 'telegram:'+tg if tg.isdigit() and int(tg)>0 else None
        if identity:identities.setdefault(identity,[]).append(user['id'])
        changes={}
        if 'balance_minor' not in user:
            changes.update(balance_minor=int((Decimal(str(user.get('balance',0)))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP)),balance_currency='USD')
        if changes:db.users.update_one({'_id':user['_id']},{'$set':changes})
    for identity,ids in identities.items():
        if len(ids)!=1:continue
        update={'identity_key':identity}
        if identity.startswith('email:'):update['email']=identity[6:]
        db.users.update_one({'id':ids[0],'identity_key':{'$exists':False}},{'$set':update})
    service=0
    for client in db.xray_clients.find({}):
        changes={}
        if 'ownership' not in client:changes['ownership']='legacy_manual';changes['migration_note']='Owner/order not inferred; manual assignment requires administrator verification'
        if hashlib.sha256(client['uuid'].encode()).hexdigest()==BRIDGE_HASH:changes.update(is_service=True,ownership='service_bridge');service+=1
        if changes:db.xray_clients.update_one({'_id':client['_id']},{'$set':changes})
    if service!=1:raise RuntimeError('Expected exactly one existing service bridge; migration stopped')
    db.servers.update_many({'host':{'$in':['93.188.206.85','167.17.182.242']}},{'$set':{'status':'legacy_hidden','migration_note':'Historical OpenVPN catalog entry; not part of the current VLESS network'}})
    for identifier,host,country,code,name in NODES:
        db.servers.update_one({'id':identifier},{'$set':{'host':host,'country':country,'country_code':code,'name':name,'protocol':'VLESS','status':'active'},'$setOnInsert':{'max_clients':100,'current_clients':0,'created_at':now}},upsert=True)
    db.invitations.update_one({'code':'5575','vpn_grant':{'$exists':False}},{'$set':{'vpn_grant':{'duration_days':365,'devices':4,'name':'12 месяцев (Промо)'},'grant_migration_at':now}})
    db.orders.update_many({'status':'delivered_demo'},{'$set':{'migration_review':'payment_and_access_not_verified'}})
    def ensure_unique(collection,fields):
        if isinstance(fields,str):fields=[(fields,1)]
        for index in db[collection].list_indexes():
            if list(index['key'].items())==fields and index.get('unique') and not index.get('partialFilterExpression'):return
        options={'unique':True,'name':'teavpn_unique_'+'_'.join(field for field,_ in fields)}
        if len(fields)==1:options['partialFilterExpression']={fields[0][0]:{'$type':'string'}}
        db[collection].create_index(fields,**options)
    for collection in ['users','admins','orders','certificates','servers','xray_clients']:
        ensure_unique(collection,'id')
    for collection,field in [('users','identity_key'),('xray_clients','uuid'),('xray_clients','sub_token'),('xray_clients','order_device'),('orders','payment_token'),('gift_certificates','code')]:
        ensure_unique(collection,field)
    for collection,fields in [('xray_traffic_daily',[('uuid',1),('node',1),('date',1)]),('node_traffic_daily',[('node',1),('date',1)])]:
        # Earlier collectors did not use transactions; fail on existing duplicates instead of silently discarding usage.
        ensure_unique(collection,fields)
    print(json.dumps({'migration':'3.1.0','users_preserved':len(users),'service_bridges':service,'legacy_unassigned_clients':db.xray_clients.count_documents({'ownership':'legacy_manual'}),'active_catalog_nodes':5}))

if __name__=='__main__':main()
