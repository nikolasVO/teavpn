"""Only the reviewed registry can supply URLs or browser scenarios."""
import hashlib
import json
from pathlib import Path
import re
import stat

from .guard import approved_url, hostname, Rejected

REGISTRY = Path(__file__).resolve().parents[3]/'shared/network/service-probes/profiles.json'


def scenario_digest(row):
    definition={key:row.get(key) for key in ('service_id','scenario_id','url','allowed_domains',
        'expected_heading','product_link_pattern','min_product_links','essential_api')}
    return hashlib.sha256(json.dumps(definition,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def load_profiles(path=REGISTRY):
    source_path=Path(path);info=source_path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size>1_000_000 or info.st_mode&0o022:
        raise Rejected('unsafe_profile_registry')
    document = json.loads(source_path.read_text())
    if document.get('schema_version') != 1 or not isinstance(document.get('profiles'), list):
        raise Rejected('invalid_profile_registry')
    result = {}
    if len(document['profiles'])>100:
        raise Rejected('profile_capacity')
    for source in document['profiles']:
        row = dict(source)
        identity = row['service_id']
        if identity in result or not re.fullmatch('[a-z0-9][a-z0-9-]{0,79}', identity):
            raise Rejected('duplicate_or_invalid_profile')
        if row['profile_status'] not in ('VERIFIED', 'UNVERIFIED') or type(row['revision']) is not int or row['revision'] < 1:
            raise Rejected('invalid_profile_revision')
        if type(row.get('enabled')) is not bool:
            raise Rejected('invalid_profile_enabled')
        roots = [hostname(value) for value in row['allowed_domains']]
        if not roots or len(roots) > 24 or len(set(roots)) != len(roots):
            raise Rejected('invalid_profile_domains')
        row['allowed_domains'] = roots
        approved_url(row['url'], roots)
        if row['scenario_id'] != 'public-catalog-v1' and row['scenario_id'] != 'unverified-public-page-v1':
            raise Rejected('unknown_scenario')
        if row['profile_status'] == 'VERIFIED' and not re.fullmatch(r'[0-9a-f]{64}',str(row.get('verification_evidence_sha256',''))):
            raise Rejected('verified_profile_requires_actual_evidence')
        if row['scenario_id']=='public-catalog-v1':
            if not isinstance(row.get('expected_heading'),str) or not 1<=len(row['expected_heading'])<=160:
                raise Rejected('catalog_heading_required')
            pattern=row.get('product_link_pattern')
            if not isinstance(pattern,str) or not 1<=len(pattern)<=512:
                raise Rejected('catalog_product_pattern_required')
            re.compile(pattern)
        apis=row.get('essential_api',[])
        if not isinstance(apis,list) or len(apis)>8:
            raise Rejected('essential_api_capacity')
        identifiers=set()
        for api in apis:
            if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,79}',api['id']) or api['id'] in identifiers:
                raise Rejected('invalid_essential_api_id')
            identifiers.add(api['id'])
            approved_url('https://'+api['host']+'/',roots)
            if len(api['path_pattern'])>512 or not api['success_statuses'] or any(type(code)is not int or not 200<=code<=299 for code in api['success_statuses']):
                raise Rejected('invalid_essential_api_contract')
            re.compile(api['path_pattern'])
        row['profile_sha256'] = hashlib.sha256(json.dumps(source, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        row['scenario_definition_sha256']=scenario_digest(row)
        result[identity] = row
    return result
