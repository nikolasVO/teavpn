"""One approved isolated public scenario, without queue, Mongo or route writes."""
import argparse
import asyncio
import json

from .broker import load_egresses
from .daemon import private_json
from .guard import Rejected
from .profiles import load_profiles
from .worker import probe


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',default='/etc/teavpn/service-probes/worker.json')
    parser.add_argument('--service',required=True)
    parser.add_argument('--egress',required=True)
    args=parser.parse_args()
    settings=private_json(args.config)
    profile=load_profiles(settings['profiles_file'])[args.service]
    if not profile['enabled']:raise Rejected('profile_not_enabled')
    egress=load_egresses(settings['egress_registry_file'])[args.egress]
    result=asyncio.run(probe(profile,egress,settings))
    print(json.dumps(result,sort_keys=True),flush=True)


if __name__=='__main__':main()
