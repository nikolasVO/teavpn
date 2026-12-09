#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include "bridge.h"

typedef struct {
    tea_gost_bridge *bridge;
    JavaVM *vm;
    jobject service;
    jmethodID protect;
} handle;

static int protect_socket(int fd, void *opaque) {
    handle *h = opaque;
    JNIEnv *env = NULL;
    int attached = 0;
    jint result = (*h->vm)->GetEnv(h->vm, (void **)&env, JNI_VERSION_1_6);
    if (result == JNI_EDETACHED) {
        if ((*h->vm)->AttachCurrentThread(h->vm, &env, NULL) != JNI_OK) return 0;
        attached = 1;
    } else if (result != JNI_OK) return 0;
    jboolean ok = (*env)->CallBooleanMethod(env, h->service, h->protect, (jint)fd);
    if ((*env)->ExceptionCheck(env)) { (*env)->ExceptionClear(env); ok = JNI_FALSE; }
    if (attached) (*h->vm)->DetachCurrentThread(h->vm);
    return ok == JNI_TRUE;
}

JNIEXPORT jlongArray JNICALL Java_app_teavpn_android_vpn_GostNative_start(
        JNIEnv *env, jobject self, jstring host, jint port, jstring certificate, jobject service) {
    (void)self;
    if (!host || !certificate || !service || (port != 443 && port < 1024) || port > 65535) return NULL;
    handle *h = calloc(1, sizeof(*h));
    if (!h || (*env)->GetJavaVM(env, &h->vm) != JNI_OK) { free(h); return NULL; }
    h->service = (*env)->NewGlobalRef(env, service);
    jclass type = (*env)->GetObjectClass(env, service);
    h->protect = type ? (*env)->GetMethodID(env, type, "protect", "(I)Z") : NULL;
    if (type) (*env)->DeleteLocalRef(env, type);
    if (!h->service || !h->protect || (*env)->ExceptionCheck(env)) goto failed;
    const char *address = (*env)->GetStringUTFChars(env, host, NULL);
    const char *pem = (*env)->GetStringUTFChars(env, certificate, NULL);
    if (address && pem) {
        tea_gost_options options = {0};
        options.listen_ip = "127.0.0.1"; options.peer_ip = address; options.peer_port = (uint16_t)port;
        options.server_name = "gost.teavpn.cc"; options.trusted_pem = pem;
        options.max_connections = 32; options.idle_seconds = 300;
        options.protect = protect_socket; options.protect_context = h;
        h->bridge = tea_gost_start(&options);
    }
    if (address) (*env)->ReleaseStringUTFChars(env, host, address);
    if (pem) (*env)->ReleaseStringUTFChars(env, certificate, pem);
    if (!h->bridge) goto failed;
    jlong values[2] = {(jlong)(intptr_t)h, tea_gost_port(h->bridge)};
    jlongArray output = (*env)->NewLongArray(env, 2);
    if (!output) goto failed;
    (*env)->SetLongArrayRegion(env, output, 0, 2, values);
    return output;
failed:
    if (h->bridge) tea_gost_stop(h->bridge);
    if (h->service) (*env)->DeleteGlobalRef(env, h->service);
    free(h); return NULL;
}

JNIEXPORT void JNICALL Java_app_teavpn_android_vpn_GostNative_stop(JNIEnv *env, jobject self, jlong value) {
    (void)self;
    handle *h = (handle *)(intptr_t)value;
    if (!h) return;
    tea_gost_stop(h->bridge);
    (*env)->DeleteGlobalRef(env, h->service); free(h);
}
