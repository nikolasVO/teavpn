#define _POSIX_C_SOURCE 200809L
#include "bridge.h"
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include <openssl/err.h>
#include <openssl/pem.h>
#include <openssl/provider.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>

#define SUITE "TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_L"
#define CAPACITY 1024
#define BUFFER_SIZE 16384
#ifdef TEA_GOST_BUILTIN
extern OSSL_provider_init_fn GOST_provider_init;
#endif

typedef struct {
    struct tea_gost_bridge *owner;
    int tls_fd, plain_fd, occupied;
} session;
struct tea_gost_bridge {
    OSSL_LIB_CTX *libctx;
    OSSL_PROVIDER *standard, *gost;
    SSL_CTX *tls;
    BIO_METHOD *socket_bio;
    int listener, stopping, server;
    uint16_t port;
    struct sockaddr_storage peer;
    socklen_t peer_size;
    char name[254];
    unsigned maximum, idle;
    tea_gost_protect protect;
    void *protect_context;
    pthread_t acceptor;
    pthread_mutex_t lock;
    pthread_cond_t drained;
    tea_gost_stats stats;
    session sessions[CAPACITY];
};

static int64_t now_ms(void) {
    struct timespec value;
    clock_gettime(CLOCK_MONOTONIC, &value);
    return (int64_t)value.tv_sec * 1000 + value.tv_nsec / 1000000;
}
static int nonblocking(int fd) {
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) return 0;
    if (fcntl(fd, F_SETFD, FD_CLOEXEC) < 0) return 0;
#ifdef SO_NOSIGPIPE
    int yes = 1;
    if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof(yes)) < 0) return 0;
#endif
    return 1;
}
static int address(const char *text, uint16_t port, struct sockaddr_storage *out, socklen_t *size) {
    memset(out, 0, sizeof(*out));
    struct sockaddr_in *v4 = (struct sockaddr_in *)out;
    if (text && inet_pton(AF_INET, text, &v4->sin_addr) == 1) {
        v4->sin_family = AF_INET; v4->sin_port = htons(port); *size = sizeof(*v4); return 1;
    }
    struct sockaddr_in6 *v6 = (struct sockaddr_in6 *)out;
    if (text && inet_pton(AF_INET6, text, &v6->sin6_addr) == 1) {
        v6->sin6_family = AF_INET6; v6->sin6_port = htons(port); *size = sizeof(*v6); return 1;
    }
    return 0;
}
static int wait_fd(int fd, short events, int64_t deadline) {
    int64_t remaining = deadline - now_ms();
    if (remaining <= 0) return 0;
    struct pollfd item = {fd, events, 0};
    int result;
    do { result = poll(&item, 1, (int)remaining); } while (result < 0 && errno == EINTR);
    return result > 0 && !(item.revents & (POLLERR | POLLNVAL | POLLHUP));
}
static int connect_peer(session *s, int tls_side) {
    tea_gost_bridge *b = s->owner;
    int fd = socket(b->peer.ss_family, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    if (!nonblocking(fd) || (!b->server && b->protect && !b->protect(fd, b->protect_context))) {
        close(fd); return -1;
    }
    pthread_mutex_lock(&b->lock);
    if (b->stopping) { pthread_mutex_unlock(&b->lock); close(fd); return -1; }
    if (tls_side) s->tls_fd = fd; else s->plain_fd = fd;
    int result = connect(fd, (struct sockaddr *)&b->peer, b->peer_size);
    pthread_mutex_unlock(&b->lock);
    if (result < 0 && errno != EINPROGRESS) return -1;
    if (result < 0 && !wait_fd(fd, POLLOUT, now_ms() + 10000)) return -1;
    int error = 0; socklen_t size = sizeof(error);
    if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) < 0 || error) return -1;
    return fd;
}
static int handshake(SSL *tls, int fd, int server, int require_client) {
    int64_t deadline = now_ms() + 10000;
    for (;;) {
        int result = server ? SSL_accept(tls) : SSL_connect(tls);
        if (result == 1) break;
        int error = SSL_get_error(tls, result);
        if (error != SSL_ERROR_WANT_READ && error != SSL_ERROR_WANT_WRITE) return 0;
        if (!wait_fd(fd, error == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT, deadline)) return 0;
    }
    X509 *peer = SSL_get1_peer_certificate(tls);
    int verified = ((server && !require_client) || (peer && SSL_get_verify_result(tls) == X509_V_OK)) &&
        SSL_version(tls) == TLS1_3_VERSION && strcmp(SSL_get_cipher_name(tls), SUITE) == 0;
    X509_free(peer);
    return verified;
}
static ssize_t plain_send(int fd, const void *data, size_t size) {
#ifdef MSG_NOSIGNAL
    return send(fd, data, size, MSG_NOSIGNAL);
#else
    return send(fd, data, size, 0);
#endif
}
static int bio_create(BIO *bio) { BIO_set_init(bio, 0); BIO_set_data(bio, NULL); return 1; }
static int bio_destroy(BIO *bio) { if (bio) { BIO_set_data(bio, NULL); BIO_set_init(bio, 0); } return 1; }
static int bio_read(BIO *bio, char *out, int size) {
    int *fd = BIO_get_data(bio);
    if (!fd || !out || size <= 0) return 0;
    BIO_clear_retry_flags(bio);
    ssize_t n = recv(*fd, out, (size_t)size, 0);
    if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) BIO_set_retry_read(bio);
    return (int)n;
}
static int bio_write(BIO *bio, const char *data, int size) {
    int *fd = BIO_get_data(bio);
    if (!fd || !data || size <= 0) return 0;
    BIO_clear_retry_flags(bio);
    ssize_t n = plain_send(*fd, data, (size_t)size);
    if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) BIO_set_retry_write(bio);
    return (int)n;
}
static long bio_control(BIO *bio, int command, long number, void *data) {
    (void)bio; (void)number; (void)data;
    return command == BIO_CTRL_FLUSH ? 1 : 0;
}
/* One SSL object belongs to one worker. Buffers and their retry arguments stay
 * stable across WANT_READ/WANT_WRITE. No unbounded queues or thread per packet. */
static int relay(session *s, SSL *tls) {
    unsigned char up[BUFFER_SIZE], down[BUFFER_SIZE];
    size_t up_size = 0, up_offset = 0, down_size = 0, down_offset = 0;
    int plain_eof = 0, tls_eof = 0, sent_close = 0, plain_closed = 0;
    short read_want = POLLIN, write_want = POLLOUT;
    int64_t activity = now_ms();
    for (;;) {
        int progress = 0;
        if (up_size > up_offset) {
            int n = SSL_write(tls, up + up_offset, (int)(up_size - up_offset));
            if (n > 0) { up_offset += (size_t)n; progress = 1; write_want = POLLOUT; }
            else {
                int error = SSL_get_error(tls, n);
                if (error != SSL_ERROR_WANT_READ && error != SSL_ERROR_WANT_WRITE) return 0;
                write_want = error == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT;
            }
            if (up_offset == up_size) up_size = up_offset = 0;
        }
        if (down_size > down_offset) {
            ssize_t n = plain_send(s->plain_fd, down + down_offset, down_size - down_offset);
            if (n > 0) { down_offset += (size_t)n; progress = 1; }
            else if (n == 0 || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) return 0;
            if (down_offset == down_size) down_size = down_offset = 0;
        }
        if (!plain_eof && up_size == 0) {
            ssize_t n = recv(s->plain_fd, up, sizeof(up), 0);
            if (n > 0) { up_size = (size_t)n; progress = 1; }
            else if (n == 0) plain_eof = 1;
            else if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) return 0;
        }
        if (!tls_eof && down_size == 0) {
            int n = SSL_read(tls, down, sizeof(down));
            if (n > 0) { down_size = (size_t)n; progress = 1; read_want = POLLIN; }
            else {
                int error = SSL_get_error(tls, n);
                if (error == SSL_ERROR_ZERO_RETURN) tls_eof = 1;
                else if (error == SSL_ERROR_WANT_READ || error == SSL_ERROR_WANT_WRITE)
                    read_want = error == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT;
                else return 0; /* Unexpected EOF is never a successful TLS close. */
            }
        }
        if (plain_eof && up_size == 0 && !sent_close) {
            int n = SSL_shutdown(tls);
            if (n >= 0) sent_close = 1;
            else {
                int error = SSL_get_error(tls, n);
                if (error != SSL_ERROR_WANT_READ && error != SSL_ERROR_WANT_WRITE) return 0;
                if (!wait_fd(s->tls_fd, error == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT, now_ms() + 1000)) return 0;
            }
        }
        if (tls_eof && down_size == 0 && !plain_closed) {
            shutdown(s->plain_fd, SHUT_WR); plain_closed = 1;
        }
        if (tls_eof && plain_eof && !up_size && !down_size && sent_close) return 1;
        if (progress) { activity = now_ms(); continue; }
        int64_t remaining = activity + (int64_t)s->owner->idle * 1000 - now_ms();
        if (remaining <= 0) return 0;
        struct pollfd items[2] = {
            {s->tls_fd, (short)((!tls_eof && !down_size ? read_want : 0) | (up_size ? write_want : 0)), 0},
            {s->plain_fd, (short)((!plain_eof && !up_size ? POLLIN : 0) | (down_size ? POLLOUT : 0)), 0}
        };
        if (!items[0].events) items[0].fd = -1;
        if (!items[1].events) items[1].fd = -1;
        int n = poll(items, 2, remaining > 1000 ? 1000 : (int)remaining);
        if (n < 0 && errno != EINTR) return 0;
        if ((items[0].revents | items[1].revents) & (POLLERR | POLLNVAL)) return 0;
        /* HUP still requires reading buffered bytes; recv/SSL_read decides EOF. */
    }
}
static void *worker(void *opaque) {
    session *s = opaque;
    tea_gost_bridge *b = s->owner;
    /* Upstream GOST KDF helpers fetch algorithms through the thread's default
     * context. Keep that default private to this worker, and restore it before
     * releasing the worker's ownership of the bridge. */
    OSSL_LIB_CTX *previous_context = OSSL_LIB_CTX_set0_default(b->libctx);
    SSL *tls = NULL;
    int authenticated = 0, success = 0;
    if (!b->server && connect_peer(s, 1) < 0) goto done;
    tls = SSL_new(b->tls);
    if (!tls) goto done;
    BIO *bio = BIO_new(b->socket_bio);
    if (!bio) goto done;
    BIO_set_data(bio, &s->tls_fd); BIO_set_init(bio, 1);
    SSL_set_bio(tls, bio, bio);
    if (!b->server && (!SSL_set_tlsext_host_name(tls, b->name) || !SSL_set1_host(tls, b->name))) goto done;
    if (!handshake(tls, s->tls_fd, b->server,
                   (SSL_CTX_get_verify_mode(b->tls) & SSL_VERIFY_FAIL_IF_NO_PEER_CERT) != 0)) goto done;
    authenticated = 1;
    pthread_mutex_lock(&b->lock); b->stats.authenticated++; pthread_mutex_unlock(&b->lock);
    /* A server never opens the plaintext backend before client authentication. */
    if (b->server && connect_peer(s, 0) < 0) goto done;
    success = relay(s, tls);
done:
#ifdef TEA_GOST_DEBUG
    if (!authenticated) ERR_print_errors_fp(stderr);
#endif
    SSL_free(tls);
    ERR_clear_error();
    OPENSSL_thread_stop_ex(b->libctx);
    OSSL_LIB_CTX_set0_default(previous_context);
    pthread_mutex_lock(&b->lock);
    if (s->tls_fd >= 0) close(s->tls_fd);
    if (s->plain_fd >= 0) close(s->plain_fd);
    s->tls_fd = s->plain_fd = -1; s->occupied = 0;
    if (!authenticated || !success) b->stats.failed++;
    b->stats.active--; pthread_cond_broadcast(&b->drained);
    pthread_mutex_unlock(&b->lock);
    return NULL;
}
static void *accept_connections(void *opaque) {
    tea_gost_bridge *b = opaque;
    for (;;) {
        pthread_mutex_lock(&b->lock); int stop = b->stopping; pthread_mutex_unlock(&b->lock);
        if (stop) return NULL;
        struct pollfd item = {b->listener, POLLIN, 0};
        if (poll(&item, 1, 100) <= 0) continue;
        int fd = accept(b->listener, NULL, NULL);
        if (fd < 0) continue;
        if (!nonblocking(fd)) { close(fd); continue; }
        pthread_mutex_lock(&b->lock);
        session *s = NULL;
        if (!b->stopping && b->stats.active < b->maximum)
            for (unsigned i = 0; i < CAPACITY; i++) if (!b->sessions[i].occupied) { s = &b->sessions[i]; break; }
        if (!s) { b->stats.rejected++; close(fd); pthread_mutex_unlock(&b->lock); continue; }
        s->owner = b; s->occupied = 1;
        s->tls_fd = b->server ? fd : -1; s->plain_fd = b->server ? -1 : fd;
        b->stats.accepted++; b->stats.active++;
        pthread_attr_t attributes; pthread_attr_init(&attributes);
        pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
        pthread_attr_setstacksize(&attributes, 512 * 1024);
        pthread_t thread;
        int result = pthread_create(&thread, &attributes, worker, s);
        pthread_attr_destroy(&attributes);
        if (result) { close(fd); s->occupied = 0; s->tls_fd = s->plain_fd = -1; b->stats.active--; b->stats.failed++; }
        pthread_mutex_unlock(&b->lock);
    }
}
static int credentials(tea_gost_bridge *b, const tea_gost_options *o) {
    if ((!o->server || o->require_client_certificate) &&
        (!o->trusted_pem || strlen(o->trusted_pem) > 65536)) return 0;
    if ((o->certificate_pem == NULL) != (o->key_pem == NULL)) return 0;
    if (o->server && !o->certificate_pem) return 0;
    if ((o->certificate_pem && strlen(o->certificate_pem) > 65536) ||
        (o->key_pem && strlen(o->key_pem) > 65536)) return 0;
    int ok = 1;
    if (o->trusted_pem) {
    BIO *bio = BIO_new_mem_buf(o->trusted_pem, -1);
    X509 *ca = X509_new_ex(b->libctx, NULL);
    if (!bio || !ca || !PEM_read_bio_X509(bio, &ca, NULL, NULL)) { X509_free(ca); ca = NULL; }
    BIO_free(bio);
    if (!ca) return 0;
    ok = X509_STORE_add_cert(SSL_CTX_get_cert_store(b->tls), ca);
    X509_free(ca);
    }
    if (!o->certificate_pem) return ok;
    BIO *bio = BIO_new_mem_buf(o->certificate_pem, -1);
    X509 *cert = X509_new_ex(b->libctx, NULL);
    if (!bio || !cert || !PEM_read_bio_X509(bio, &cert, NULL, NULL)) { X509_free(cert); cert = NULL; }
    BIO_free(bio);
    bio = BIO_new_mem_buf(o->key_pem, -1);
    EVP_PKEY *key = bio ? PEM_read_bio_PrivateKey_ex(bio, NULL, NULL, NULL, b->libctx, NULL) : NULL;
    BIO_free(bio);
    ok = ok && cert && key && SSL_CTX_use_certificate(b->tls, cert) &&
        SSL_CTX_use_PrivateKey(b->tls, key) && SSL_CTX_check_private_key(b->tls);
    X509_free(cert); EVP_PKEY_free(key);
    return ok;
}
static void dispose(tea_gost_bridge *b) {
    if (!b) return;
    if (b->listener >= 0) close(b->listener);
    SSL_CTX_free(b->tls); BIO_meth_free(b->socket_bio);
    OSSL_PROVIDER_unload(b->gost); OSSL_PROVIDER_unload(b->standard);
    if (b->libctx) OPENSSL_thread_stop_ex(b->libctx);
    OSSL_LIB_CTX_free(b->libctx);
    pthread_cond_destroy(&b->drained); pthread_mutex_destroy(&b->lock); free(b);
}
tea_gost_bridge *tea_gost_start(const tea_gost_options *o) {
    if (!o || !o->peer_port || o->max_connections < 1 || o->max_connections > CAPACITY ||
        o->idle_seconds < 1 || o->idle_seconds > 3600 || (o->server != 0 && o->server != 1) ||
        (o->require_client_certificate != 0 && o->require_client_certificate != 1) ||
        !o->listen_ip || !o->peer_ip ||
        (!o->server && strcmp(o->listen_ip, "127.0.0.1")) ||
        (o->server && strcmp(o->peer_ip, "127.0.0.1")) ||
        !o->server_name || !strlen(o->server_name) || strlen(o->server_name) > 253 ||
        strspn(o->server_name, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-") != strlen(o->server_name)) return NULL;
#ifdef __ANDROID__
    if (!o->server && !o->protect) return NULL;
#endif
    tea_gost_bridge *b = calloc(1, sizeof(*b));
    if (!b) return NULL;
    b->listener = -1; pthread_mutex_init(&b->lock, NULL); pthread_cond_init(&b->drained, NULL);
    b->server = o->server; b->maximum = o->max_connections; b->idle = o->idle_seconds;
    b->protect = o->protect; b->protect_context = o->protect_context;
    memcpy(b->name, o->server_name, strlen(o->server_name) + 1);
    struct sockaddr_storage local; socklen_t local_size;
    if (!address(o->listen_ip, o->listen_port, &local, &local_size) ||
        !address(o->peer_ip, o->peer_port, &b->peer, &b->peer_size)) goto failed;
    b->libctx = OSSL_LIB_CTX_new();
    if (!b->libctx) goto failed;
    b->standard = OSSL_PROVIDER_load(b->libctx, "default");
#ifdef TEA_GOST_BUILTIN
    if (!OSSL_PROVIDER_add_builtin(b->libctx, "tea-gost", GOST_provider_init)) goto failed;
    b->gost = OSSL_PROVIDER_load(b->libctx, "tea-gost");
#else
    if (!o->provider_path || o->provider_path[0] != '/') goto failed;
    b->gost = OSSL_PROVIDER_load(b->libctx, o->provider_path);
#endif
    if (!b->standard || !b->gost) goto failed;
    b->socket_bio = BIO_meth_new(BIO_TYPE_SOURCE_SINK | BIO_get_new_index(), "TeaVPN protected socket");
    if (!b->socket_bio || !BIO_meth_set_create(b->socket_bio, bio_create) ||
        !BIO_meth_set_destroy(b->socket_bio, bio_destroy) || !BIO_meth_set_read(b->socket_bio, bio_read) ||
        !BIO_meth_set_write(b->socket_bio, bio_write) || !BIO_meth_set_ctrl(b->socket_bio, bio_control)) goto failed;
    b->tls = SSL_CTX_new_ex(b->libctx, NULL, TLS_method());
    if (!b->tls || !SSL_CTX_set_min_proto_version(b->tls, TLS1_3_VERSION) ||
        !SSL_CTX_set_max_proto_version(b->tls, TLS1_3_VERSION) ||
        !SSL_CTX_set_ciphersuites(b->tls, SUITE) || !SSL_CTX_set1_groups_list(b->tls, "GC256A") ||
        !SSL_CTX_set1_sigalgs_list(b->tls, "gostr34102012_256a") || !credentials(b, o)) goto failed;
    int verify_client = o->server && o->require_client_certificate;
    SSL_CTX_set_verify(b->tls, !o->server ? SSL_VERIFY_PEER :
                       (verify_client ? SSL_VERIFY_PEER | SSL_VERIFY_FAIL_IF_NO_PEER_CERT : SSL_VERIFY_NONE), NULL);
    SSL_CTX_set_verify_depth(b->tls, 2);
    SSL_CTX_set_max_cert_list(b->tls, 16384);
    SSL_CTX_set_session_cache_mode(b->tls, SSL_SESS_CACHE_OFF);
    SSL_CTX_set_num_tickets(b->tls, 0);
    SSL_CTX_set_options(b->tls, SSL_OP_NO_COMPRESSION | SSL_OP_NO_RENEGOTIATION);
    SSL_CTX_set_mode(b->tls, SSL_MODE_ENABLE_PARTIAL_WRITE);
    b->listener = socket(local.ss_family, SOCK_STREAM, 0);
    if (b->listener < 0 || !nonblocking(b->listener) ||
        bind(b->listener, (struct sockaddr *)&local, local_size) < 0 || listen(b->listener, 128) < 0 ||
        getsockname(b->listener, (struct sockaddr *)&local, &local_size) < 0) goto failed;
    b->port = local.ss_family == AF_INET ? ntohs(((struct sockaddr_in *)&local)->sin_port) : ntohs(((struct sockaddr_in6 *)&local)->sin6_port);
    if (pthread_create(&b->acceptor, NULL, accept_connections, b)) goto failed;
    OPENSSL_thread_stop_ex(b->libctx);
    return b;
failed:
    ERR_clear_error(); dispose(b); return NULL;
}
uint16_t tea_gost_port(tea_gost_bridge *b) { return b ? b->port : 0; }
void tea_gost_snapshot(tea_gost_bridge *b, tea_gost_stats *stats) {
    if (!b || !stats) return;
    pthread_mutex_lock(&b->lock); *stats = b->stats; pthread_mutex_unlock(&b->lock);
}
void tea_gost_stop(tea_gost_bridge *b) {
    if (!b) return;
    pthread_mutex_lock(&b->lock); b->stopping = 1; pthread_mutex_unlock(&b->lock);
    pthread_join(b->acceptor, NULL);
    pthread_mutex_lock(&b->lock);
    for (unsigned i = 0; i < CAPACITY; i++) if (b->sessions[i].occupied) {
        if (b->sessions[i].tls_fd >= 0) shutdown(b->sessions[i].tls_fd, SHUT_RDWR);
        if (b->sessions[i].plain_fd >= 0) shutdown(b->sessions[i].plain_fd, SHUT_RDWR);
    }
    while (b->stats.active) pthread_cond_wait(&b->drained, &b->lock);
    pthread_mutex_unlock(&b->lock); dispose(b);
}
