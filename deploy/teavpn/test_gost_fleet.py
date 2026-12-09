import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from deploy.teavpn import deploy_gost_fleet as fleet
from deploy.teavpn.mobile_ingress import haproxy_config

class FleetTests(unittest.TestCase):
 def test_front_keeps_every_existing_tls_route_and_only_adds_gost(self):
  original=haproxy_config();updated=fleet.front_config(original)
  additions='    acl gost_tls req.ssl_sni -i gost.teavpn.cc\n    use_backend gost_transport if gost_tls\n'
  backend='backend gost_transport\n    server gost 127.0.0.1:24443 maxconn 512\n'
  self.assertEqual(updated.replace(additions,'').removesuffix(backend),original)
  with self.assertRaises(ValueError):fleet.front_config(updated)
  with self.assertRaises(ValueError):fleet.front_config('unrelated production config')
 def test_rollback_refuses_to_replace_newer_ingress(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);front=root/'front.cfg';front.write_text('newer config');private=root/'private';private.mkdir()
   (private/'receipt.json').write_text(json.dumps({'front_sha256':'0'*64}))
   with patch.object(fleet,'FRONT',front),patch.object(fleet,'PRIVATE',private),patch.object(fleet,'run') as command:
    with self.assertRaises(RuntimeError):fleet.rollback()
    command.assert_not_called();self.assertEqual(front.read_text(),'newer config')
 def test_production_unit_has_no_daily_disconnect_and_retains_resource_limits(self):
  unit=fleet.service(Path('/opt/teavpn/gost-bridge/test'))
  self.assertIn(' - 0 512 900\n',unit);self.assertIn('MemoryMax=512M',unit);self.assertIn('TasksMax=600',unit)
  self.assertIn('DynamicUser=true',unit);self.assertIn('WantedBy=multi-user.target',unit)
if __name__=='__main__':unittest.main()
