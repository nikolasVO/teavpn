"""An outage must not redirect the probes used to prove route recovery."""
import importlib.util
import json
from pathlib import Path
import sys


DEPLOY=Path(__file__).resolve().parents[2]/'deploy/teavpn'
sys.path.insert(0,str(DEPLOY))
spec=importlib.util.spec_from_file_location('ru_fallback_monitor_test',DEPLOY/'ru_fallback.py')
fallback=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fallback)


def test_recovery_canaries_cannot_enter_auto_ru_exceptions(tmp_path,monkeypatch):
    monkeypatch.setattr(fallback,'BASE',tmp_path)
    monkeypatch.setattr(fallback,'ACCESS_LOG',tmp_path/'access.log')
    (tmp_path/'ru-fallback-sites.json').write_text(json.dumps({'domains':[
        'www.cloudflare.com','WWW.GSTATIC.COM','gosuslugi.ru','avito.ru']}))
    (tmp_path/'access.log').write_text(
        '2026/11/15 12:00:00.000 from 127.0.0.1:1000 accepted tcp:www.cloudflare.com:443 [in -> out] email: fixture\n')
    assert fallback.candidates()==['gosuslugi.ru','avito.ru']
