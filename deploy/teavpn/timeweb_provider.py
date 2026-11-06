"""Small Timeweb adapter. Mutations have no retries; no resource deletion API.

Reference: timeweb-cloud/sdk-go, CreateServer / ServersPreset / Vds models.
Only non-secret fields survive parsing a server (the API can return root_pass).
"""
from decimal import Decimal, InvalidOperation
import ipaddress

import httpx


class ProviderError(RuntimeError):
    pass


class TimewebProvider:
    def __init__(self, token, client=None):
        if not token:
            raise ProviderError('Timeweb token is not configured')
        self.client = client or httpx.Client(timeout=25, follow_redirects=False, trust_env=False)
        self.token = token

    def request(self, method, path, **kwargs):
        try:
            response = self.client.request(method, 'https://api.timeweb.cloud/api/v1/' + path,
                                           headers={'Authorization': 'Bearer ' + self.token}, **kwargs)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            # Never propagate provider response bodies, credentials or request headers.
            raise ProviderError('Timeweb request failed; reconcile mutations before retrying') from None

    @staticmethod
    def public_server(server):
        addresses = []
        for network in server.get('networks', []):
            if network.get('type') != 'public':
                continue
            for item in network.get('ips', []):
                try:
                    address = ipaddress.ip_address(item['ip'])
                    if address.version == 4 and address.is_global:
                        addresses.append(str(address))
                except (ValueError, KeyError, TypeError):
                    continue
        return {key: server.get(key) for key in ('id', 'name', 'comment', 'status', 'preset_id')} | {
            'address': addresses[0] if len(addresses) == 1 else None}

    def quote(self, template, extra_rub):
        presets = self.request('GET', 'presets/servers')['server_presets']
        matches = [p for p in presets if p['id'] == template['preset_id']]
        if len(matches) != 1:
            raise ProviderError('Approved preset is unavailable')
        try:
            price = Decimal(str(matches[0]['price'])) + Decimal(str(extra_rub))
            if not price.is_finite() or price <= 0 or Decimal(str(extra_rub)) < 0:
                raise ValueError('Invalid quote')
            return int((price * 100).to_integral_value(rounding='ROUND_CEILING'))
        except (ValueError, InvalidOperation):
            raise ProviderError('A valid RUB preset quote and ancillary cost allowance are required') from None

    def find(self, operation_id):
        matches = []
        for offset in range(0, 10000, 100):
            data = self.request('GET', 'servers', params={'limit': 100, 'offset': offset})
            servers = data['servers']
            matches.extend(self.public_server(s) for s in servers
                           if s.get('comment') == 'teavpn-failover:' + operation_id)
            if len(servers) < 100:
                break
        else:
            raise ProviderError('Inventory pagination limit reached')
        if len(matches) > 1:
            raise ProviderError('Duplicate resources require operator reconciliation')
        return matches[0] if matches else None

    def create(self, template, operation_id):
        allowed = {'preset_id', 'image_id', 'os_id', 'ssh_keys_ids', 'availability_zone', 'project_id', 'cloud_init'}
        if set(template) - allowed or not template.get('preset_id') or not template.get('ssh_keys_ids'):
            raise ProviderError('A fixed preset and owner SSH keys are required')
        # The template is operator-owned. Never clone a live server/DB or pass root passwords.
        payload = dict(template, name='teavpn-failover-' + operation_id,
                       comment='teavpn-failover:' + operation_id)
        return self.public_server(self.request('POST', 'servers', json=payload)['server'])

    def get(self, server_id):
        return self.public_server(self.request('GET', 'servers/' + str(int(server_id)))['server'])
