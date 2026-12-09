#define _POSIX_C_SOURCE 200809L
/* Local root-only issuance. No network, paths from profiles, or process config. */
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <openssl/err.h>
#include <openssl/pem.h>
#include <openssl/provider.h>
#include <openssl/rand.h>
#include <openssl/x509v3.h>
extern OSSL_provider_init_fn GOST_provider_init;
static BIO *output(const char *path) {
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    if (fd < 0) return NULL;
    BIO *bio = BIO_new_fd(fd, BIO_CLOSE); if (!bio) close(fd); return bio;
}
static int extension(X509 *cert, X509 *issuer, int nid, const char *value) {
    X509V3_CTX context; X509V3_set_ctx(&context, issuer, cert, NULL, NULL, 0);
    X509_EXTENSION *ext = X509V3_EXT_conf_nid(NULL, &context, nid, (char *)value);
    int ok = ext && X509_add_ext(cert, ext, -1); X509_EXTENSION_free(ext); return ok;
}
int main(int argc, char **argv) {
    if (argc != 4 && argc != 6) return 2;
    int authority = strcmp(argv[1], "ca") == 0;
    if ((!authority && strcmp(argv[1], "server")) || argc != (authority ? 4 : 6)) return 2;
    int ok = 0;
    OSSL_LIB_CTX *libctx = OSSL_LIB_CTX_new();
    if (!libctx || !OSSL_PROVIDER_add_builtin(libctx, "gost", GOST_provider_init)) return 1;
    OSSL_PROVIDER *standard = OSSL_PROVIDER_load(libctx, "default"), *gost = OSSL_PROVIDER_load(libctx, "gost");
    OSSL_LIB_CTX *previous = OSSL_LIB_CTX_set0_default(libctx);
    EVP_PKEY_CTX *keyctx = EVP_PKEY_CTX_new_from_name(libctx, "gost2012_256", NULL);
    EVP_PKEY *key = NULL, *signer = NULL; X509 *issuer = NULL, *cert = X509_new_ex(libctx, NULL);
    BIO *bio = NULL; EVP_MD_CTX *signctx = EVP_MD_CTX_new();
    if (!standard || !gost || !keyctx || !cert || !signctx || EVP_PKEY_keygen_init(keyctx) <= 0 ||
        EVP_PKEY_CTX_ctrl_str(keyctx, "paramset", "TCA") <= 0 || EVP_PKEY_keygen(keyctx, &key) <= 0) goto done;
    if (!authority) {
        bio = BIO_new_file(argv[4], "rb"); issuer = X509_new_ex(libctx, NULL);
        if (!bio || !issuer || !PEM_read_bio_X509(bio, &issuer, NULL, NULL)) goto done;
        BIO_free(bio); bio = BIO_new_file(argv[5], "rb");
        signer = bio ? PEM_read_bio_PrivateKey_ex(bio, NULL, NULL, NULL, libctx, NULL) : NULL;
        if (!signer || !X509_check_private_key(issuer, signer) || X509_check_ca(issuer) <= 0) goto done;
        BIO_free(bio); bio = NULL;
    }
    unsigned char serial[16]; if (RAND_bytes_ex(libctx, serial, sizeof(serial), 0) != 1) goto done;
    serial[0] &= 0x7f; serial[0] |= 1;
    BIGNUM *number = BN_bin2bn(serial, sizeof(serial), NULL);
    ASN1_INTEGER *asn = number ? BN_to_ASN1_INTEGER(number, NULL) : NULL; BN_free(number);
    if (!asn) goto done;
    int assigned = X509_set_serialNumber(cert, asn); ASN1_INTEGER_free(asn); if (!assigned) goto done;
    X509_NAME *subject = X509_get_subject_name(cert);
    if (!X509_set_version(cert, 2) || !X509_gmtime_adj(X509_getm_notBefore(cert), -300) ||
        !X509_gmtime_adj(X509_getm_notAfter(cert), (authority ? 1825L : 90L) * 86400) ||
        !X509_NAME_add_entry_by_txt(subject, "CN", MBSTRING_ASC,
            (const unsigned char *)(authority ? "TeaVPN GOST transport CA" : "gost.teavpn.cc"), -1, -1, 0) ||
        !X509_set_issuer_name(cert, authority ? subject : X509_get_subject_name(issuer)) || !X509_set_pubkey(cert, key) ||
        !extension(cert, authority ? cert : issuer, NID_basic_constraints, authority ? "critical,CA:TRUE,pathlen:0" : "critical,CA:FALSE") ||
        !extension(cert, authority ? cert : issuer, NID_key_usage, authority ? "critical,keyCertSign,cRLSign" : "critical,digitalSignature") ||
        (!authority && (!extension(cert, issuer, NID_ext_key_usage, "serverAuth") ||
                       !extension(cert, issuer, NID_subject_alt_name, "DNS:gost.teavpn.cc")))) goto done;
    if (EVP_DigestSignInit_ex(signctx, NULL, "md_gost12_256", libctx, NULL, authority ? key : signer, NULL) <= 0 ||
        X509_sign_ctx(cert, signctx) <= 0) goto done;
    bio = output(argv[3]); if (!bio || !PEM_write_bio_PrivateKey(bio, key, NULL, NULL, 0, NULL, NULL) || BIO_flush(bio) <= 0) goto done;
    BIO_free(bio); bio = output(argv[2]); if (!bio || !PEM_write_bio_X509(bio, cert) || BIO_flush(bio) <= 0) goto done;
    ok = 1;
done:
    if (!ok) { fprintf(stderr, "gost_certificate_issuance_failed\n"); ERR_print_errors_fp(stderr); }
    BIO_free(bio); EVP_MD_CTX_free(signctx); X509_free(cert); X509_free(issuer);
    EVP_PKEY_free(key); EVP_PKEY_free(signer); EVP_PKEY_CTX_free(keyctx);
    OSSL_LIB_CTX_set0_default(previous); OPENSSL_thread_stop_ex(libctx);
    OSSL_PROVIDER_unload(gost); OSSL_PROVIDER_unload(standard); OSSL_LIB_CTX_free(libctx);
    return ok ? 0 : 1;
}
