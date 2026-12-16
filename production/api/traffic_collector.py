"""Persist cumulative snapshots and deltas in one Mongo transaction; never reset live counters."""
import asyncio, logging
from datetime import datetime,timezone
from services.node_control import control
from services.billing import transaction
logger=logging.getLogger(__name__)


def parse_stats(stats):
    result={}
    for item in stats.get('stat',[]):
        parts=item.get('name','').split('>>>')
        if len(parts)!=4 or parts[0]!='user' or parts[3] not in ('uplink','downlink'):continue
        key=parts[1].split('_')[0][:8]
        entry=result.setdefault(key,{'up':0,'down':0})
        entry['up' if parts[3]=='uplink' else 'down']+=max(0,int(item.get('value',0)))
    return result


def deltas(current,previous):
    return {key:{direction:max(0,value[direction]-previous.get(key,{}).get(direction,0)) for direction in ['up','down']} for key,value in current.items()}


async def collect_traffic(db):
    all_nodes=await asyncio.to_thread(control,'stats')
    nodes={name:sample for name,sample in all_nodes.items() if sample.get('billable',True)}
    samples=[(node,sample['generation'],parse_stats(sample['xray']),sample['sampled_ns'])
             for node,sample in nodes.items() if 'generation' in sample and 'xray' in sample]
    samples += [(node+'-HY2',sample['hysteria']['generation'],sample['hysteria']['counters'],sample['sampled_ns']) for node,sample in nodes.items() if sample.get('hysteria')]
    samples += [(node+'-DIRECT', sample['emergency']['generation'], parse_stats(sample['emergency']['xray']), sample['emergency']['sampled_ns'])
                for node, sample in all_nodes.items() if not sample.get('billable', True)
                and sample.get('emergency', {}).get('billable') is True]
    # Dedicated strict inbounds have their own lifetime/counter generation.
    # Infrastructure-only egress samples never enter a customer's quota.
    samples += [(node+'-PINNED', strict['generation'], parse_stats(strict['xray']), strict['sampled_ns'])
                for node, sample in nodes.items() for current in [sample.get('pinned_ru', {})]
                for strict in [*current.get('drained', []), current]
                if strict.get('billable') is True and 'generation' in strict and 'xray' in strict]
    for node,generation,current,sampled_ns in samples:
        snapshot_id=node+':'+generation;now=datetime.now(timezone.utc);day=now.strftime('%Y-%m-%d')
        async def persist(session):
            previous=await db.traffic_snapshots.find_one({'_id':snapshot_id},session=session)
            if previous and previous.get('sampled_ns',0)>=sampled_ns:return
            delta=deltas(current,(previous or {}).get('counters',{}))
            clients=await db.xray_clients.find({}, {'_id':0,'uuid':1,'is_service':1,'name':1,'retail_entitlement_id':1},session=session).to_list(10000)
            by8={c['uuid'][:8]:c for c in clients}
            if len(by8)!=len(clients):raise ValueError('Ambiguous legacy traffic identifier')
            node_up=node_down=0
            for key,usage in delta.items():
                client=by8.get(key)
                if not client:continue
                node_up+=usage['up'];node_down+=usage['down']
                if client.get('is_service'):continue
                total=usage['up']+usage['down']
                if not total:continue
                await db.xray_clients.update_one({'uuid':client['uuid']},{'$inc':{'traffic_used_bytes':total,'traffic_up_bytes':usage['up'],'traffic_down_bytes':usage['down'],f'traffic_by_node.{node}':total},'$set':{'traffic_last_seen':now.isoformat(),'traffic_last_node':node}},session=session)
                if client.get('retail_entitlement_id'):
                    from services.retail_fulfillment import record_usage
                    await record_usage(db,client['retail_entitlement_id'],total,now,session)
                await db.xray_traffic_daily.update_one({'uuid':client['uuid'],'date':day,'node':node},{'$inc':usage,'$set':{'name':client.get('name'),'retention_at':now}},upsert=True,session=session)
            await db.node_traffic_daily.update_one({'node':node,'date':day},{'$inc':{'up':node_up,'down':node_down},'$set':{'retention_at':now}},upsert=True,session=session)
            await db.traffic_snapshots.update_one({'_id':snapshot_id},{'$set':{'counters':current,'sampled_at':now.isoformat(),'sampled_ns':sampled_ns,'node':node}},upsert=True,session=session)
        await transaction(db,persist)
    from services.retail_fulfillment import tick
    await tick(db)


async def traffic_overview(db,days=14):
    days=max(1,min(int(days),366));since=(datetime.now(timezone.utc).timestamp()-days*86400)
    day=datetime.fromtimestamp(since,tz=timezone.utc).strftime('%Y-%m-%d')
    records=await db.xray_traffic_daily.find({'date':{'$gte':day}},{'_id':0}).to_list(100000)
    per_client={};per_day={}
    for d in records:
        c=per_client.setdefault(d['uuid'],{'period_bytes':0,'nodes':{},'days':{}});size=d.get('up',0)+d.get('down',0)
        c['period_bytes']+=size;c['nodes'][d['node']]=c['nodes'].get(d['node'],0)+size;c['days'][d['date']]=c['days'].get(d['date'],0)+size
        per_day[d['date']]=per_day.get(d['date'],0)+size
    nodes=await db.node_traffic_daily.find({'date':{'$gte':day}},{'_id':0}).to_list(10000);per_node={}
    for n in nodes:per_node[n['node']]=per_node.get(n['node'],0)+n.get('up',0)+n.get('down',0)
    return {'days':days,'per_client':per_client,'per_day':dict(sorted(per_day.items())),'per_node':per_node}
