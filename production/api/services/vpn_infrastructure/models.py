"""Strict administrative input contracts. Secrets are references, never key material."""
import re
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Protocol = Literal['vless_xhttp_tls', 'vless_reality', 'amneziawg_3_1']
ClientType = Literal['android', 'ios', 'openwrt', 'third_party']
Scope = Literal['device', 'user', 'group', 'plan', 'global']
Identifier = str

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class Endpoint(StrictModel):
    protocol: Protocol
    host: str = Field(default='', max_length=253)
    port: int = Field(default=443, ge=1, le=65535)
    server_name: str = Field(default='', max_length=253)
    path: str = Field(default='/', max_length=512)
    xhttp_host: str = Field(default='', max_length=253)
    alpn: list[Literal['h2','http/1.1']] = Field(default_factory=lambda: ['h2'], min_length=1, max_length=2)
    fingerprint: Literal['chrome','firefox','safari','ios','android','edge','random','randomized'] = 'chrome'
    spider_x: str = Field(default='/', max_length=256)
    awg_version: Literal['3.1'] = '3.1'
    public_key: str = Field(default='', max_length=256)
    short_id: str = Field(default='', max_length=16)
    template_tag: Optional[str] = Field(default=None, min_length=1, max_length=100)
    secret_ref: Optional[str] = Field(default=None, max_length=200)
    @field_validator('host', 'server_name')
    @classmethod
    def hostname(cls, value):
        if value and (not re.fullmatch(r'[A-Za-z0-9.:[\]_-]+', value) or '..' in value):
            raise ValueError('Use a hostname or IP address without URL or credentials')
        return value
    @field_validator('secret_ref')
    @classmethod
    def secret_reference(cls, value):
        if value and not re.fullmatch(r'vault:[A-Za-z0-9_-]{1,180}', value):
            raise ValueError('Use a vault: encrypted secret reference')
        return value
    @model_validator(mode='after')
    def usable(self):
        if not self.host and not self.template_tag:
            raise ValueError('Endpoint host or canonical template_tag is required')
        if not self.path.startswith('/') or '?' in self.path or '#' in self.path:
            raise ValueError('Invalid transport path')
        if self.short_id and not re.fullmatch(r'(?:[0-9a-fA-F]{2}){1,8}', self.short_id):
            raise ValueError('REALITY short_id must contain at most 8 hexadecimal bytes')
        if self.protocol == 'vless_reality' and not self.template_tag and (not self.server_name or not self.public_key):
            raise ValueError('REALITY requires server_name and public_key')
        return self

class ServerInput(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    country_code: str = Field(pattern=r'^[A-Z]{2}$')
    region: str = Field(default='', max_length=100)
    provider: str = Field(default='', max_length=120)
    asn: Optional[int] = Field(default=None, ge=1, le=4294967295)
    roles: list[Literal['entry','relay','exit']] = Field(min_length=1, max_length=3)
    protocols: list[Protocol] = Field(min_length=1, max_length=3)
    endpoints: list[Endpoint] = Field(min_length=1, max_length=3)
    status: Literal['active','disabled','retired'] = 'active'
    maintenance: bool = False
    priority: int = Field(default=100, ge=0, le=10000)
    fallback_server_ids: list[str] = Field(default_factory=list, max_length=20)
    @model_validator(mode='after')
    def endpoint_protocols(self):
        if len(set(self.roles)) != len(self.roles) or len(set(self.protocols)) != len(self.protocols):
            raise ValueError('Duplicate roles or protocols')
        actual = [endpoint.protocol for endpoint in self.endpoints]
        if len(set(actual)) != len(actual) or set(actual) != set(self.protocols):
            raise ValueError('Each supported protocol requires exactly one endpoint')
        if len(set(self.fallback_server_ids)) != len(self.fallback_server_ids):
            raise ValueError('Duplicate fallback servers')
        return self

class RouteInput(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal['direct','ru_relay']
    entry_node_id: str = Field(min_length=1, max_length=100)
    exit_node_id: str = Field(min_length=1, max_length=100)
    entry_protocol: Protocol
    transit_protocol: Optional[Protocol] = None
    exit_country: str = Field(pattern=r'^[A-Z]{2}$')
    fallback_route_ids: list[str] = Field(default_factory=list, max_length=20)
    auto_failover: bool = False
    status: Literal['active','disabled','test'] = 'test'
    @model_validator(mode='after')
    def consistent(self):
        if self.kind == 'direct' and (self.entry_node_id != self.exit_node_id or self.transit_protocol):
            raise ValueError('Direct routes require identical entry/exit and no transit')
        if self.kind == 'ru_relay' and (self.entry_node_id == self.exit_node_id or not self.transit_protocol):
            raise ValueError('RU relay requires distinct nodes and encrypted transit protocol')
        if len(set(self.fallback_route_ids)) != len(self.fallback_route_ids):
            raise ValueError('Duplicate fallback routes')
        return self

class GroupInput(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    user_ids: list[str] = Field(default_factory=list, max_length=500)
    @field_validator('user_ids')
    @classmethod
    def unique_users(cls, values):
        if len(set(values)) != len(values) or any(not v or len(v)>100 for v in values):
            raise ValueError('Group members must be unique user IDs')
        return values

class AssignmentSelector(StrictModel):
    scope: Scope
    target_ids: list[str] = Field(default_factory=list, max_length=500)
    device_type: Optional[ClientType] = None
    @model_validator(mode='after')
    def valid_targets(self):
        if self.scope == 'global' and (self.target_ids or self.device_type):
            raise ValueError('Global assignment has no target IDs')
        if self.scope != 'global' and not self.target_ids and not (self.scope == 'device' and self.device_type):
            raise ValueError('Target IDs are required')
        if self.device_type and self.scope != 'device':
            raise ValueError('Device type selector requires device scope')
        if len(set(self.target_ids)) != len(self.target_ids) or any(not v or len(v)>100 for v in self.target_ids):
            raise ValueError('Target IDs must be unique')
        return self

class AssignmentPreviewInput(StrictModel):
    selector: AssignmentSelector
    exit_country: str = Field(pattern=r'^[A-Z]{2}$')
    route_id: str = Field(min_length=1, max_length=100)
    client_type: Optional[ClientType] = None

    @model_validator(mode='after')
    def selector_client_compatible(self):
        if self.selector.device_type and self.client_type and self.selector.device_type != self.client_type:
            raise ValueError('Client type must match the selected device type')
        return self

class ApplyInput(StrictModel):
    preview_id: str = Field(min_length=1, max_length=100)

class RollbackInput(StrictModel):
    audit_id: str = Field(min_length=1, max_length=100)
