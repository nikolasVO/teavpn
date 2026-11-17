from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'deploy/teavpn'))
from retired_drain import due, record


def test_dead_hosts_have_backoff_and_only_one_can_block_each_pass():
    nodes = [{'name':name, 'host':host} for name,host in [('OLD1','192.0.2.1'),('OLD2','192.0.2.2')]]
    state = {'schema_version':1,'hosts':{}}
    assert due(nodes,state,100)==[nodes[0]]
    state = record(state,nodes[0]['host'],False,100)
    assert due(nodes,state,101)==[nodes[1]]
    state = record(state,nodes[1]['host'],False,101)
    assert due(nodes,state,102)==[]
    assert due(nodes,state,131)==[nodes[0]]
    for t in range(132,200):state=record(state,nodes[0]['host'],False,t)
    assert state['hosts'][nodes[0]['host']]['next_attempt_at']==199+3600


def test_confirmed_revocation_is_not_repeated_but_explicit_operator_can_retry():
    nodes=[{'name':'OLD','host':'192.0.2.1'}]
    state=record({'schema_version':1,'hosts':{}},nodes[0]['host'],True,100)
    assert due(nodes,state,10000)==[]
    assert due(nodes,state,101,'OLD')==nodes
