"""One registered public browser scenario through one exact approved egress."""
import asyncio
import hashlib
import json
import time

from .guard import Rejected
from .namespace import IsolatedJob


async def probe(profile,egress,settings):
    manager=IsolatedJob(settings)
    try:
        return await asyncio.wait_for(manager.run(profile,egress),55)
    except Exception as error:
        reason=str(error) if isinstance(error,Rejected) else 'supervisor_failed'
        return {'schema_version':1,'service_id':profile['service_id'],'scenario_id':profile['scenario_id'],
                'profile_revision':profile['revision'],'egress_id':egress['id'],'expected_exit_ip':egress['expected_exit_ip'],
                'exit_ip':None,'egress_verified':False,'checked_at':time.time(),'status':'NETWORK_ERROR','reason':reason,
                'confidence':'low','scenario_completed':False,'profile_verified':profile['profile_status']=='VERIFIED',
                'explicit_restriction':False,'visible_blocking_message':False,'verified_api_denial':False,
                'environment_sha256':hashlib.sha256(b'isolated-renderer-not-started').hexdigest(),
                'evidence_sha256':hashlib.sha256(reason.encode()).hexdigest()}
    finally:
        # Cleanup failures deliberately fail the job/daemon; never claim success.
        await manager.close()
