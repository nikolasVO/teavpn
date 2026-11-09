import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { assignmentPayload, compatibleServers, ids, infrastructureError, measurementFor, metric, redact, serverPayload, validateRoute } from '../src/pages/admin/infrastructureModel.mjs';
const server = (id,country_code,roles=['entry','exit']) => ({id,name:id,country_code,roles,protocols:['vless_xhttp_tls','vless_reality'],status:'active'});
const servers = [server('RU1','RU',['entry','relay']),server('RU2','RU',['entry','relay']),server('DE1','DE'),server('NL1','NL')];
const direct = {name:'Direct DE',kind:'direct',entry_node_id:'DE1',exit_node_id:'DE1',entry_protocol:'vless_xhttp_tls',transit_protocol:null,exit_country:'DE',fallback_route_ids:[],auto_failover:false,status:'test'};
const relay = {...direct,name:'RU1 DE1',kind:'ru_relay',entry_node_id:'RU1',transit_protocol:'vless_reality'};
test('direct route remains pinned and rejects different physical exit',()=>{
  assert.equal(validateRoute(direct,servers).entry_node_id,'DE1');
  assert.throws(()=>validateRoute({...direct,exit_node_id:'NL1'},servers));
  assert.throws(()=>validateRoute({...direct,exit_country:'NL'},servers));
});
test('RU relay requires Russian entry, entry + relay roles, foreign exit and encrypted transit',()=>{
  assert.equal(validateRoute(relay,servers).exit_node_id,'DE1');
  for (const patch of [{entry_node_id:'NL1'},{transit_protocol:null},{exit_country:'RU',exit_node_id:'RU2'},{entry_protocol:'amneziawg_3_1'}]) assert.throws(()=>validateRoute({...relay,...patch},servers));
  assert.throws(()=>validateRoute(relay,servers.map(item=>item.id==='RU1'?{...item,roles:['entry']}:item)));
});
test('fallback is explicit, country-bound and cannot silently change client engine',()=>{
  const reserve={...relay,id:'reserve',entry_node_id:'RU2',status:'active'};
  assert.deepEqual(validateRoute({...relay,auto_failover:true,fallback_route_ids:['reserve']},servers,[reserve]).fallback_route_ids,['reserve']);
  assert.equal(validateRoute(relay,servers,[reserve]).auto_failover,false);
  assert.throws(()=>validateRoute({...relay,fallback_route_ids:['reserve']},servers,[{...reserve,exit_country:'NL'}]));
  assert.throws(()=>validateRoute({...relay,fallback_route_ids:['reserve']},servers,[{...reserve,entry_protocol:'amneziawg_3_1'}]));
});
test('retired servers and incompatible protocols are not selectable',()=>{
  assert.equal(compatibleServers([...servers,{...servers[0],id:'retired',status:'retired'}],'vless_xhttp_tls','entry').length,4);
  assert.deepEqual(compatibleServers(servers,'amneziawg_3_1','entry'),[]);
  assert.throws(()=>validateRoute(direct,servers.map(item=>item.id==='DE1'?{...item,status:'retired'}:item)));
});
test('country scoped assignment sends policy target only, without arbitrary server data',()=>{
  const payload=assignmentPayload({scope:'user',targets:'a, b\na',exit_country:'de',route_id:'r1',client_type:'android',entry_node_id:'injected'});
  assert.deepEqual(payload,{selector:{scope:'user',target_ids:['a','b'],device_type:null},exit_country:'DE',route_id:'r1',client_type:'android'});
  assert.throws(()=>assignmentPayload({scope:'user',targets:'',exit_country:'DE',route_id:'r1'}));
  assert.deepEqual(ids('a;b,a\nb'),['a','b']);
});
test('global and device-type bulk selectors are explicit',()=>{
  assert.deepEqual(assignmentPayload({scope:'global',targets:'ignored',exit_country:'DE',route_id:'r1'}).selector,{scope:'global',target_ids:[],device_type:null});
  assert.deepEqual(assignmentPayload({scope:'device',device_type:'openwrt',exit_country:'DE',route_id:'r1'}).selector,{scope:'device',target_ids:[],device_type:'openwrt'});
  assert.throws(()=>assignmentPayload({scope:'unknown',exit_country:'DE',route_id:'r1'}));
});
test('missing measurements stay absent while measured zero stays zero',()=>{
  for (const value of [null,undefined,'',false,NaN,Infinity]) assert.equal(metric(value),'—');
  assert.equal(metric(0),'0');
  const measured={scope:'server',target_id:'DE1',observed_at:'2026-11-09T00:00:00Z',metrics:{cpu_percent:0}};
  assert.equal(measurementFor({metrics:{measurements:[measured]}},'server','DE1'),measured);
  assert.equal(measurementFor({metrics:{measurements:[measured]}},'route','DE1'),null);
});
test('audit details recursively redact credentials and configs',()=>{
  const value=redact({changes:[{secret_ref:'vault:secret',private_key:'private',config:{uuid:'secret'},name:'DE1'}]});
  assert.equal(value.changes[0].name,'DE1');
  assert.equal(JSON.stringify(value).includes('vault:secret'),false);
  assert.equal(JSON.stringify(value).includes('private"'),false);
});
test('server PUT drops read-only metadata and keeps blank secret references omitted',()=>{
  const payload=serverPayload({...servers[2],name:' DE1 ',country_code:'de',priority:10,maintenance:true,fallback_server_ids:[],revision:99,health:{status:'healthy'},endpoints:[{protocol:'vless_xhttp_tls',host:'vpn.example.test',port:443,secret_configured:true,secret_ref:'',canonical_template_digest:'value'}]});
  assert.equal(payload.country_code,'DE');assert.equal(payload.name,'DE1');assert.equal(payload.revision,undefined);assert.equal(payload.health,undefined);
  assert.throws(()=>serverPayload({...payload,endpoints:[{...payload.endpoints[0],secret_ref:'raw-private-key'}]}));
  assert.equal(payload.endpoints[0].secret_ref,undefined);assert.equal(payload.endpoints[0].secret_configured,undefined);assert.equal(payload.endpoints[0].canonical_template_digest,undefined);
});
test('API conflict details preserve migration and readiness prerequisites',()=>{
  assert.equal(infrastructureError({response:{status:409,data:{detail:'Run migration first'}}}),'Run migration first');
  assert.equal(infrastructureError({response:{status:422,data:{detail:[{msg:'Invalid protocol'}]}}}),'Invalid protocol');
});
test('sidecar navigation is scoped to administration and does not read account credentials',()=>{
  const source=readFileSync(new URL('../infrastructure-navigation.js',import.meta.url),'utf8');
  assert.equal(source.includes('localStorage'),false);assert.equal(source.includes('fetch('),false);
  assert.ok(source.includes('link.href = "/admin/infrastructure/"'));assert.ok(source.includes('/admin/servers'));assert.ok(source.includes('admin\\/login'));
});
