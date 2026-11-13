#!/usr/bin/env python3
"""Create and remove one explicit zero-money release fixture; exercise the real worker and tunnel."""
import copy,json,os,secrets,subprocess,sys,time,urllib.request,urllib.error
from pathlib import Path
from datetime import datetime,timezone
from pymongo import MongoClient
sys.path.insert(0,'/usr/local/lib/teavpn')
from canary import probe


def main():
    os.umask(0o077)
    operator=json.loads(Path('/etc/teavpn/mongo-operator.json').read_text());client=MongoClient(operator['uri']);db=client[operator['database']]
    fixture='release-smoke-'+secrets.token_hex(12);before={c['uuid'] for c in db.xray_clients.find({},{'uuid':1})};checks=[]
    now=datetime.now(timezone.utc).isoformat()
    try:
        with client.start_session() as session:
            with session.start_transaction():
                db.users.insert_one({'id':fixture,'status':'active','balance':0,'balance_minor':0,'balance_currency':'USD','is_release_fixture':True,'created_at':now},session=session)
                db.orders.insert_one({'id':fixture,'user_id':fixture,'server_id':'tea-nl-main','plan_id':None,'plan_name':'Temporary release verification','devices':1,'duration_days':1,'amount':0,'currency':'USD','status':'paid','payment_method':'release_verification_no_money','settled_at':now,'created_at':now,'is_release_fixture':True},session=session)
                db.provisioning_jobs.insert_one({'_id':fixture,'order_id':fixture,'status':'pending','attempts':0,'created_at':now},session=session)
        for _ in range(90):
            order=db.orders.find_one({'id':fixture})
            if order and order.get('status')=='delivered':break
            time.sleep(2)
        else:raise RuntimeError('Actual provisioning worker did not finish within the release window')
        record=db.xray_clients.find_one({'order_id':fixture})
        if not record or record.get('status')!='active':raise RuntimeError('No ready profile')
        checks.append('actual_worker_created_linked_profile_on_all_nodes')
        base='http://127.0.0.1:8001/api/sub/'+record['sub_token']
        responses=[]
        for suffix in ['/full-config','/happ']:
            with urllib.request.urlopen(base+suffix,timeout=15) as response:
                if response.status!=200:raise RuntimeError('Profile export failed')
                responses.append(json.load(response))
        if (not isinstance(responses[0],dict) or not isinstance(responses[1],list)
                or not responses[1] or responses[0]!=responses[1][0]):
            raise RuntimeError('Happ automatic choice differs from the single-config export')
        outbound=next(o for o in responses[0]['outbounds'] if o.get('protocol')=='vless')
        result=probe(outbound)
        if not result.get('up'):raise RuntimeError('Freshly provisioned identity cannot pass authenticated traffic')
        checks.append('new_identity_passed_authenticated_tunnel_probe')
        db.xray_clients.update_one({'id':record['id']},{'$set':{'traffic_limit_gb':1,'traffic_used_bytes':1073741824}})
        try:
            urllib.request.urlopen(base,timeout=10)
        except urllib.error.HTTPError as error:
            if error.code!=404:raise RuntimeError('Quota rejection returned unexpected status')
        else:raise RuntimeError('Quota-exhausted subscription was exported')
        subprocess.run(['/usr/local/sbin/teavpn-xray-control','sync'],capture_output=True,check=True,timeout=180)
        if probe(outbound).get('up'):raise RuntimeError('Quota-exhausted identity still authenticates')
        checks.append('quota_blocks_exports_and_actual_tunnel_authentication')
        db.xray_clients.update_one({'id':record['id']},{'$set':{'traffic_limit_gb':None,'traffic_used_bytes':0,'expires_at':'2020-01-01T00:00:00+00:00'}})
        try:urllib.request.urlopen(base,timeout=10)
        except urllib.error.HTTPError as error:
            if error.code!=404:raise RuntimeError('Expiry rejection returned unexpected status')
        else:raise RuntimeError('Expired subscription was exported')
        checks.append('expired_profile_is_not_exported')
    finally:
        fixture_uuids=[c['uuid'] for c in db.xray_clients.find({'user_id':fixture},{'uuid':1})]
        db.xray_traffic_daily.delete_many({'uuid':{'$in':fixture_uuids}})
        for identity in fixture_uuids:db.traffic_snapshots.update_many({}, {'$unset':{'counters.'+identity[:8]:''}})
        db.certificates.delete_many({'user_id':fixture});db.xray_clients.delete_many({'user_id':fixture});db.orders.delete_many({'id':fixture,'is_release_fixture':True});db.provisioning_jobs.delete_one({'_id':fixture});db.users.delete_one({'id':fixture,'is_release_fixture':True})
        subprocess.run(['/usr/local/sbin/teavpn-xray-control','sync'],capture_output=True,check=True,timeout=180)
        after={c['uuid'] for c in db.xray_clients.find({},{'uuid':1})}
        if not before.issubset(after):raise RuntimeError('An existing identity was removed')
        if db.xray_clients.count_documents({'user_id':fixture}) or db.users.count_documents({'id':fixture}):raise RuntimeError('Release fixture was not removed')
        client.close()
    print(json.dumps({'live_checks':checks,'passed':len(checks),'fixture_removed':True,'existing_identities_preserved':True,'real_payment_created':False}))

if __name__=='__main__':main()
