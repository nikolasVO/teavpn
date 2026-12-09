#ifndef TEAVPN_GOST_BRIDGE_H
#define TEAVPN_GOST_BRIDGE_H
#include <stdint.h>

/* No process-wide OpenSSL configuration, routes, DNS, or trust-store changes. */
typedef struct tea_gost_bridge tea_gost_bridge;
typedef int (*tea_gost_protect)(int fd, void *context);
typedef struct {
    int server;
    const char *listen_ip;       /* Numeric; clients must use 127.0.0.1. */
    uint16_t listen_port;        /* Zero allocates an ephemeral port. */
    const char *peer_ip;         /* Numeric; servers must use 127.0.0.1. */
    uint16_t peer_port;
    const char *server_name;
    const char *trusted_pem;
    const char *certificate_pem;
    const char *key_pem;
    int require_client_certificate; /* Server: inner VLESS remains authoritative. */
    const char *provider_path;   /* NULL for statically linked provider. */
    unsigned max_connections;   /* 1..1024; mobile callers use 32. */
    unsigned idle_seconds;      /* 1..3600 */
    tea_gost_protect protect;    /* Android VpnService.protect, before connect. */
    void *protect_context;      /* Must remain alive until stop returns. */
} tea_gost_options;
typedef struct {
    uint64_t accepted, authenticated, failed, rejected;
    unsigned active;
} tea_gost_stats;

/* Returns only after the listener is bound. NULL means failure, with no listener. */
tea_gost_bridge *tea_gost_start(const tea_gost_options *options);
uint16_t tea_gost_port(tea_gost_bridge *bridge);
void tea_gost_snapshot(tea_gost_bridge *bridge, tea_gost_stats *stats);
/* Stops acceptance, interrupts handshakes/streams, joins workers, wipes TLS keys. */
void tea_gost_stop(tea_gost_bridge *bridge);
#endif
