#!/usr/bin/env python3
"""Run as root on the existing primary. Never prints credentials or document data."""
import base64, json, os, secrets, subprocess, time
from pathlib import Path
from urllib.parse import quote
from pymongo import MongoClient
from dotenv import dotenv_values, set_key


def main():
    envfile = Path('/var/www/vpntea/.env')
    env = dotenv_values(envfile)
    rootfile = Path('/etc/teavpn/mongo-operator.json')
    rootfile.parent.mkdir(mode=0o700, exist_ok=True)
    dbname = env['DB_NAME']
    if rootfile.exists():
        credentials = json.loads(rootfile.read_text())
        client = MongoClient(credentials['uri'], serverSelectionTimeoutMS=10000)
        client.admin.command('ping')
        hello=client.admin.command('hello')
        options=client.admin.command('getCmdLineOpts').get('parsed',{})
        if hello.get('setName')!='teavpn-rs' or not hello.get('isWritablePrimary') or options.get('security',{}).get('authorization')!='enabled':
            raise RuntimeError('Existing operator credentials found but Mongo setup is incomplete; use the recovery procedure')
        app=MongoClient(env['MONGO_URL'],serverSelectionTimeoutMS=10000)
        app[dbname].command('ping')
        print(json.dumps({'mongo_auth': True, 'replica_set': client.admin.command('hello').get('setName'), 'already_configured': True}))
        return
    client = MongoClient(env['MONGO_URL'], serverSelectionTimeoutMS=10000)
    rootpw, apppw = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
    client.admin.command('createUser', 'teavpn_operator', pwd=rootpw, roles=['root'])
    client[dbname].command('createUser', 'teavpn_api', pwd=apppw, roles=[{'role':'readWrite','db':dbname}])
    operator_uri = 'mongodb://teavpn_operator:'+quote(rootpw,safe='')+'@127.0.0.1:27017/admin?directConnection=true'
    rootfile.write_text(json.dumps({'uri':operator_uri,'database':dbname}))
    rootfile.chmod(0o600)
    keyfile = Path('/etc/teavpn/mongodb-keyfile')
    keyfile.write_bytes(base64.b64encode(secrets.token_bytes(512)))
    import pwd
    mongodb = pwd.getpwnam('mongodb')
    # Parent must allow mongodb to traverse to the keyfile, without exposing operator credentials.
    rootfile.parent.chmod(0o711)
    os.chown(keyfile, mongodb.pw_uid, mongodb.pw_gid); keyfile.chmod(0o400)
    cfg = Path('/etc/mongod.conf')
    backup = cfg.with_name('mongod.conf.teavpn-before-auth')
    if not backup.exists(): backup.write_bytes(cfg.read_bytes()); backup.chmod(0o600)
    import yaml
    settings = yaml.safe_load(cfg.read_text())
    settings['security'] = {'authorization':'enabled','keyFile':str(keyfile)}
    settings['replication'] = {'replSetName':'teavpn-rs'}
    settings['net']['bindIp'] = '127.0.0.1'
    cfg.write_text(yaml.safe_dump(settings, sort_keys=False))
    subprocess.run(['systemctl','restart','mongod'],check=True,timeout=60)
    operator = MongoClient(operator_uri, serverSelectionTimeoutMS=30000)
    for _ in range(30):
        try: operator.admin.command('ping'); break
        except Exception: time.sleep(1)
    operator.admin.command('replSetInitiate',{'_id':'teavpn-rs','members':[{'_id':0,'host':'127.0.0.1:27017'}]})
    for _ in range(60):
        if operator.admin.command('hello').get('isWritablePrimary'): break
        time.sleep(1)
    else: raise RuntimeError('Primary election did not complete; operator credentials saved in /etc/teavpn')
    appuri = 'mongodb://teavpn_api:'+quote(apppw,safe='')+'@127.0.0.1:27017/'+dbname+'?authSource='+quote(dbname)+'&replicaSet=teavpn-rs'
    set_key(str(envfile),'MONGO_URL',appuri)
    envfile.chmod(0o600)
    app = MongoClient(appuri,serverSelectionTimeoutMS=10000)
    app[dbname].command('ping')
    # A real transaction probe, no user data touched.
    with app.start_session() as session:
        with session.start_transaction():
            app[dbname].release_checks.update_one({'id':'mongo-auth'}, {'$set':{'transactions':True}},upsert=True,session=session)
    subprocess.run(['systemctl','restart','vpntea-backend'],check=True,timeout=60)
    print(json.dumps({'mongo_auth':True,'replica_set':'teavpn-rs','transactions':True,'api_restarted':True}))

if __name__ == '__main__': main()
