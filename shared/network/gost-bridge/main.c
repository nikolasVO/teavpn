#define _POSIX_C_SOURCE 200809L
#include "bridge.h"
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <openssl/crypto.h>

static volatile sig_atomic_t stopped;
static volatile sig_atomic_t report_requested;
static void stop(int unused) { (void)unused; stopped = 1; }
static void report(int unused) { (void)unused; report_requested = 1; }
static char *read_pem(const char *path) {
    FILE *file = fopen(path, "rb");
    if (!file) return NULL;
    char *result = calloc(65538, 1);
    size_t size = result ? fread(result, 1, 65537, file) : 0;
    int invalid = ferror(file) || size == 0 || size > 65536;
    fclose(file);
    if (invalid) { free(result); return NULL; }
    return result;
}
static int number(const char *value, unsigned maximum, unsigned *out) {
    char *end = NULL; unsigned long n = strtoul(value, &end, 10);
    if (!*value || *end || n > maximum) return 0;
    *out = (unsigned)n; return 1;
}
int main(int argc, char **argv) {
    /* Positional interface keeps keys out of argv: only file paths are passed. */
    if (argc != 12 && argc != 14) { fprintf(stderr, "usage: tea-gost server|client LISTEN_IP PORT PEER_IP PORT SERVER_NAME CA CERT KEY PROVIDER_MODULE LIFETIME_SECONDS [MAX_CONNECTIONS IDLE_SECONDS]\n"); return 2; }
    unsigned port, peer_port, lifetime, maximum = 32, idle = 60;
    if ((strcmp(argv[1], "server") && strcmp(argv[1], "client")) ||
        !number(argv[3], 65535, &port) || !number(argv[5], 65535, &peer_port) ||
        !number(argv[11], 86400, &lifetime) ||
        (argc == 14 && (!number(argv[12], 1024, &maximum) || !maximum ||
                        !number(argv[13], 3600, &idle) || !idle))) return 2;
    signal(SIGINT, stop); signal(SIGTERM, stop);
    signal(SIGUSR1, report);
    signal(SIGPIPE, SIG_IGN); /* CLI only; embedding applications own signals. */
    char *ca = read_pem(argv[7]), *cert = read_pem(argv[8]), *key = read_pem(argv[9]);
    tea_gost_options options = {0};
    options.server = strcmp(argv[1], "server") == 0;
    options.listen_ip = argv[2]; options.listen_port = (uint16_t)port;
    options.peer_ip = argv[4]; options.peer_port = (uint16_t)peer_port; options.server_name = argv[6];
    options.trusted_pem = ca; options.certificate_pem = cert; options.key_pem = key;
    options.require_client_certificate = strcmp(argv[7], "-") != 0;
    options.provider_path = argv[10]; options.max_connections = maximum; options.idle_seconds = idle;
    tea_gost_bridge *bridge = tea_gost_start(&options);
    free(ca); free(cert); if (key) { OPENSSL_cleanse(key, 65538); free(key); }
    if (!bridge) { fprintf(stderr, "gost_start_failed\n"); return 1; }
    printf("{\"ready\":true,\"port\":%u}\n", tea_gost_port(bridge)); fflush(stdout);
    struct timespec pause = {0, 100000000}, start, now;
    clock_gettime(CLOCK_MONOTONIC, &start);
    while (!stopped) {
        nanosleep(&pause, NULL); clock_gettime(CLOCK_MONOTONIC, &now);
        if (report_requested) {
            tea_gost_stats current; tea_gost_snapshot(bridge, &current);
            printf("{\"active\":%u,\"accepted\":%llu,\"authenticated\":%llu,\"failed\":%llu,\"rejected\":%llu}\n",
                current.active, (unsigned long long)current.accepted, (unsigned long long)current.authenticated,
                (unsigned long long)current.failed, (unsigned long long)current.rejected);
            fflush(stdout); report_requested = 0;
        }
        if (lifetime && now.tv_sec - start.tv_sec >= lifetime) break;
    }
    tea_gost_stats stats; tea_gost_snapshot(bridge, &stats); tea_gost_stop(bridge);
    printf("{\"stopped\":true,\"accepted\":%llu,\"authenticated\":%llu,\"failed\":%llu,\"rejected\":%llu}\n",
        (unsigned long long)stats.accepted, (unsigned long long)stats.authenticated,
        (unsigned long long)stats.failed, (unsigned long long)stats.rejected);
    return 0;
}
