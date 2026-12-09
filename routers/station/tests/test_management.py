"""Installer cannot hand off before a verified remote diagnostic round trip."""
from pathlib import Path
import sys
import unittest
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError
from teavpn_station import management

ROUTER='11111111-2222-4333-8444-555555555555'


class ManagementTests(unittest.TestCase):
    def fixture(self, enrolled=False):
        cloud=Mock(admin_token='fixture-admin')
        panel=Mock()
        local={'identity':{'mac':'02:12:34:56:78:90'},'independent_management':True,'capabilities':['service_console_v1'],
               'enrolled':enrolled,'enabled':enrolled,'router_id':ROUTER if enrolled else None,'agent_id':'agent'}
        panel.request.side_effect=lambda method,path,body=None: local if method=='GET' else dict(local,enrolled=True,enabled=True,router_id=ROUTER)
        details={'router':{'id':ROUTER,'online':True,'agent_id':'agent'},'jobs':[{'id':'diag','status':'succeeded'}]}
        def request(method,path,body=None,**kwargs):
            if path.endswith('/installation'):return {'router_id':ROUTER,'already_enrolled':enrolled,'enrollment_code':'fixture-code'}
            if path.endswith('/jobs'):return {'jobs':[{'id':'diag'}]}
            return details
        cloud.request.side_effect=request
        return cloud,panel,local,details

    def test_enrollment_requires_a_completed_server_to_router_round_trip(self):
        cloud,panel,_,_=self.fixture()
        result=management.connect(cloud,panel,'RD23-FIXTURE',sleep=lambda _:None)
        self.assertTrue(result['verified']);self.assertEqual(result['diagnostics_job_id'],'diag')
        self.assertEqual(panel.request.call_args_list[1].args,('POST','fleet/enroll',{'enrollment_code':'fixture-code'}))

    def test_resuming_does_not_replace_an_existing_management_key(self):
        cloud,panel,_,_=self.fixture(enrolled=True)
        management.connect(cloud,panel,'RD23-FIXTURE',sleep=lambda _:None)
        self.assertEqual(panel.request.call_count,1)

    def test_an_online_flag_without_diagnostic_result_is_insufficient(self):
        cloud,panel,_,details=self.fixture();details['jobs']=[]
        with self.assertRaises(StationError) as error:management.connect(cloud,panel,'RD23-FIXTURE',attempts=2,sleep=lambda _:None)
        self.assertEqual(error.exception.code,'MANAGEMENT_CHECK_PENDING')

    def test_legacy_shared_worker_firmware_is_not_ready_for_handoff(self):
        cloud,panel,local,_=self.fixture();local['independent_management']=False
        with self.assertRaises(StationError) as error:management.connect(cloud,panel,'RD23-FIXTURE')
        self.assertEqual(error.exception.code,'MANAGEMENT_RUNTIME_REQUIRED');cloud.request.assert_not_called()

    def test_different_agent_cannot_confirm_this_router(self):
        cloud,panel,_,details=self.fixture();details['router']['agent_id']='different-agent'
        with self.assertRaises(StationError):management.connect(cloud,panel,'RD23-FIXTURE',attempts=1,sleep=lambda _:None)

    def test_operator_login_keeps_customer_session_available_for_logout(self):
        from teavpn_station import wizard
        cloud=SimpleNamespace(admin_token=None,token='fixture-customer-token',origin='https://fixture.invalid')
        operator=Mock(admin_token='fixture-operator-token')
        io=Mock();io.ask.return_value='fixture-admin';io.secret.return_value='fixture-password'
        with tempfile.TemporaryDirectory() as home, patch('teavpn_station.provisioning.CloudAccountClient',return_value=operator), patch.object(management,'connect',return_value={'verified':True}) as connect:
            installer=wizard.Installer(Path(home).resolve()/'private',console=io)
            installer.management_setup({'router_id':'fixture-router'},cloud,Mock())
            self.assertEqual(cloud.token,'fixture-customer-token')
            self.assertIsNone(operator.admin_token)
            self.assertIs(connect.call_args.args[0],operator)


if __name__=='__main__':unittest.main()
