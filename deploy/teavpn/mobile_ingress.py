#!/usr/bin/env python3
"""Render additive, loopback-only mobile listeners and their TLS front end."""
from copy import deepcopy

MOBILE_PATH = '/api/teavpn-mobile/stream/'


def listeners(current, role):
    if role.get('mode') != 'ingress':
        raise ValueError('A Russian relay ingress is required')
    config, updated_role = deepcopy(current), deepcopy(role)
    matches = [item for item in config.get('inbounds', [])
               if item.get('tag') == 'vless-reality'
               and item.get('streamSettings', {}).get('security') == 'reality']
    if len(matches) != 1 or matches[0].get('port') not in (443, 1443):
        raise ValueError('Expected the existing REALITY ingress')
    reality = matches[0]
    reality['listen'], reality['port'] = '127.0.0.1', 1443
    reality['streamSettings'].setdefault('tcpSettings', {})['acceptProxyProtocol'] = True
    maximum = deepcopy(reality)
    maximum['tag'], maximum['port'] = 'vless-max', 1444
    camouflage = maximum['streamSettings']['realitySettings']
    camouflage.pop('target', None)
    camouflage['dest'] = 'max.ru:443'
    camouflage['serverNames'] = ['max.ru']
    xhttp = {'tag': 'vless-xhttp', 'listen': '127.0.0.1', 'port': 18081,
             'protocol': 'vless', 'settings': {'decryption': 'none', 'clients': []},
             'streamSettings': {'network': 'xhttp', 'security': 'none',
                                'xhttpSettings': {'path': MOBILE_PATH, 'mode': 'packet-up'}},
             'sniffing': deepcopy(reality.get('sniffing', {
                 'enabled': True, 'destOverride': ['http', 'tls', 'quic'], 'routeOnly': True}))}
    for item in (xhttp, maximum):
        matches = [index for index, existing in enumerate(config['inbounds'])
                   if existing.get('tag') == item['tag']]
        if len(matches) > 1:
            raise ValueError('Duplicate mobile inbound')
        if matches:
            config['inbounds'][matches[0]] = item
        else:
            config['inbounds'].append(item)
    updated_role['ingress_inbound_tags'] = ['vless-reality', 'vless-xhttp', 'vless-max']
    return config, updated_role


def haproxy_config():
    return '''global
    user haproxy
    group haproxy
    maxconn 20000
    stats socket /run/teavpn-ingress-front/admin.sock mode 600 level admin
defaults
    mode tcp
    timeout connect 5s
    timeout client 2h
    timeout server 2h
    option clitcpka
    option srvtcpka
frontend public_vpn
    bind 0.0.0.0:443
    bind :::443 v6only
    tcp-request inspect-delay 5s
    tcp-request content accept if { req.ssl_hello_type 1 }
    acl own_tls req.ssl_sni -i teavpn.cc www.teavpn.cc
    acl max_tls req.ssl_sni -i max.ru
    use_backend mobile_https if own_tls
    use_backend mobile_reality if max_tls
    default_backend existing_reality
backend existing_reality
    server reality 127.0.0.1:1443 send-proxy-v2 check inter 3s fall 2 rise 1
backend mobile_reality
    server reality 127.0.0.1:1444 send-proxy-v2 check inter 3s fall 2 rise 1
backend mobile_https
    server https 127.0.0.1:8444 send-proxy-v2 check inter 3s fall 2 rise 1
'''


def nginx_config():
    return '''server {
    listen 127.0.0.1:8444 ssl http2 proxy_protocol;
    server_name teavpn.cc www.teavpn.cc;
    ssl_certificate /etc/teavpn/tls/teavpn.cc/fullchain.pem;
    ssl_certificate_key /etc/teavpn/tls/teavpn.cc/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:TEAVPN_MOBILE:10m;
    ssl_session_timeout 1d;
    real_ip_header proxy_protocol;
    set_real_ip_from 127.0.0.1;
    access_log off;
    client_max_body_size 2m;
    location = /api/teavpn-mobile/health {
        add_header Cache-Control "no-store" always;
        return 204;
    }
    location ^~ /api/teavpn-mobile/stream/ {
        proxy_pass http://127.0.0.1:18081;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Connection "";
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
        gzip off;
    }
    location / {
        proxy_pass https://127.0.0.1:18443;
        proxy_set_header Host teavpn.cc;
        proxy_ssl_server_name on;
        proxy_ssl_name teavpn.cc;
        proxy_ssl_verify on;
        proxy_ssl_verify_depth 3;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_connect_timeout 5s;
        proxy_read_timeout 60s;
    }
}
'''


def front_unit():
    return '''[Unit]
Description=TeaVPN TLS ingress multiplexer
After=network-online.target xray.service nginx.service
Wants=network-online.target
[Service]
Type=notify
RuntimeDirectory=teavpn-ingress-front
ExecStart=/usr/sbin/haproxy -Ws -f /etc/teavpn/ingress-front.cfg -p /run/teavpn-ingress-front/master.pid
ExecReload=/usr/sbin/haproxy -c -q -f /etc/teavpn/ingress-front.cfg
ExecReload=/bin/kill -USR2 $MAINPID
Restart=on-failure
RestartSec=2
LimitNOFILE=65536
NoNewPrivileges=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/run/teavpn-ingress-front
[Install]
WantedBy=multi-user.target
'''
