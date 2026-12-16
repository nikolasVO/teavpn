from pathlib import Path
import json
import pytest
import retire_node_history as tool

SOURCE = b'''VALUE = "preserve"\ndef domains():\n    return {"pairs": []}\ndef dispatch(request):\n    action = request.get("action")\n    if action == "stats": return {"quota": 99}\n    if action == "domains": return domains()\n    raise ValueError("unsupported")\n'''


def test_retirement_preserves_other_dispatch_actions_and_is_idempotent():
    result = tool.retired_source(SOURCE);scope = {};exec(result, scope)
    assert scope['dispatch']({'action':'stats'}) == {'quota':99}
    with pytest.raises(ValueError):scope['dispatch']({'action':'domains'})
    assert b'def domains' not in result and scope['VALUE']=='preserve'
    assert tool.retired_source(result)==result


@pytest.mark.parametrize('bad', [SOURCE.replace(b'return domains()', b'return dangerous()'), SOURCE.replace(b'    raise ValueError', b'    domains()\n    raise ValueError')])
def test_unfamiliar_or_remaining_callers_are_rejected(bad):
    with pytest.raises(ValueError):tool.retired_source(bad)


def test_apply_retains_rollback_and_refuses_drift(tmp_path, monkeypatch):
    source=tmp_path/'node_control.py';source.write_bytes(SOURCE);source.chmod(0o600)
    monkeypatch.setattr(tool,'SOURCE',source);monkeypatch.setattr(tool,'BACKUPS',tmp_path/'backups')
    expected=tool.plan();source.write_bytes(SOURCE+b'# concurrent edit\n')
    with pytest.raises(RuntimeError):tool.apply(expected)
    assert source.read_bytes().endswith(b'# concurrent edit\n')
    source.write_bytes(SOURCE)
    result=tool.apply(expected)
    assert Path(result['backup']).read_bytes()==SOURCE
    assert source.read_bytes()==tool.retired_source(SOURCE)
