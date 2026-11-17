"""TCP transit with two paths to the same authenticated VPN exit.

HAProxy 2.4 bind/retry/backup reference:
https://docs.haproxy.org/2.4/configuration.html
The proxy carries opaque VLESS/REALITY bytes and has no VPN credentials.
"""
import ipaddress
import re


def endpoint(address, port):
    value = ipaddress.IPv4Address(address)
    if not value.is_global or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('A public IPv4 endpoint is required')
    return str(value) + ':' + str(port)


def configuration(primary, backup, *, bind='fd@3', sources=('193.106.175.39', '193.106.175.37'),
                  stats='/run/teavpn-transit-de/admin.sock'):
    if (bind != 'fd@3' and not re.fullmatch(r'127\.0\.0\.1:[1-9][0-9]{0,4}', bind)):
        raise ValueError('Use the existing systemd listener or a local candidate')
    if not re.fullmatch(r'/run/teavpn-[a-z0-9-]+/admin\.sock', stats):
        raise ValueError('A private runtime stats socket is required')
    origins = ' '.join(str(ipaddress.IPv4Address(value)) for value in sources)
    if not origins:
        raise ValueError('Explicit ingress sources are required')
    first, second = endpoint(*primary), endpoint(*backup)
    return f'''global
  log stdout format raw local0 info
  maxconn 1024
  nbthread 1
  stats socket {stats} mode 600 level admin

defaults
  mode tcp
  log global
  timeout connect 2s
  timeout check 2s
  timeout client 1h
  timeout server 1h
  retries 3
  option redispatch 1
  option log-health-checks

frontend encrypted_ingress
  bind {bind}
  acl authorized_ingress src {origins}
  tcp-request connection reject if !authorized_ingress
  default_backend same_country_exit

backend same_country_exit
  server direct {first} check inter 2s fastinter 500ms downinter 2s fall 2 rise 5
  server alternate {second} check inter 2s fall 2 rise 3 backup
'''


def service():
    return '''[Unit]
Description=TeaVPN encrypted DE transit with alternate network path
Requires=teavpn-transit-de.socket
After=network-online.target teavpn-transit-firewall.service

[Service]
ExecStart=/usr/sbin/haproxy -db -f /etc/teavpn-transit-de/haproxy.cfg
DynamicUser=yes
RuntimeDirectory=teavpn-transit-de
RuntimeDirectoryMode=0700
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
MemoryMax=128M
LimitNOFILE=4096
TasksMax=32
Restart=on-failure
RestartSec=1
'''
