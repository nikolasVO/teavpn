#define _GNU_SOURCE
#include "policy.h"

#include <libubox/blobmsg_json.h>
#include <libubox/uloop.h>
#include <libubus.h>

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define RUN "/tmp/teavpn"
#define CONFIG "/etc/teavpn"
#define READY RUN "/native-ready.json"
#define MAX_JSON (512U * 1024U)
#define EXIT_BUSY 75
#define EXIT_UNAVAILABLE 78
#define EXIT_TRANSPORT 69

static volatile sig_atomic_t child_pid;

static double epoch(void)
{
    struct timespec value;
    if (clock_gettime(CLOCK_REALTIME, &value))
        return (double)time(NULL);
    return (double)value.tv_sec + (double)value.tv_nsec / 1000000000.0;
}

static void deadline_signal(int signal_number)
{
    int pid = (int)child_pid;
    if (pid > 1) {
        kill(pid, SIGKILL);
        while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
    }
    _exit(signal_number == SIGALRM ? 124 : 128 + signal_number);
}

static bool private_runtime(void)
{
    if (mkdir(RUN, 0700) && errno != EEXIST)
        return false;
    struct stat info;
    return !lstat(RUN, &info) && S_ISDIR(info.st_mode) && info.st_uid == 0 && !chmod(RUN, 0700);
}

/* Missing files have the same empty-object defaults as the Python worker.
 * Malformed/non-object/oversized/symlink input is an error, never a lease. */
static struct json_object *read_object(const char *path)
{
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0)
        return errno == ENOENT ? json_object_new_object() : NULL;
    struct stat info;
    if (fstat(fd, &info) || !S_ISREG(info.st_mode) || info.st_size < 0 || info.st_size > MAX_JSON) {
        close(fd);
        return NULL;
    }
    char *data = malloc((size_t)info.st_size + 2);
    if (!data) { close(fd); return NULL; }
    size_t count = 0, limit = (size_t)info.st_size + 1;
    while (count < limit) {
        ssize_t got = read(fd, data + count, limit - count);
        if (got < 0 && errno == EINTR) continue;
        if (got < 0) { free(data); close(fd); return NULL; }
        if (!got) break;
        count += (size_t)got;
    }
    close(fd);
    if (count > (size_t)info.st_size) { free(data); return NULL; }
    data[count] = 0;
    struct json_tokener *parser = json_tokener_new_ex(32);
    if (!parser) { free(data); return NULL; }
    json_tokener_set_flags(parser, JSON_TOKENER_STRICT | JSON_TOKENER_VALIDATE_UTF8);
    struct json_object *value = json_tokener_parse_ex(parser, data, (int)count + 1);
    bool valid = json_tokener_get_error(parser) == json_tokener_success &&
        json_object_is_type(value, json_type_object);
    size_t end = json_tokener_get_parse_end(parser);
    while (end < count && (data[end] == ' ' || data[end] == '\n' || data[end] == '\r' || data[end] == '\t')) end++;
    valid = valid && end >= count;
    json_tokener_free(parser);
    free(data);
    if (!valid) { json_object_put(value); return NULL; }
    return value;
}

static bool write_object(const char *path, struct json_object *value)
{
    if (!value)
        return false;
    char temporary[PATH_MAX];
    if (snprintf(temporary, sizeof(temporary), "%s.native-XXXXXX", path) >= (int)sizeof(temporary))
        return false;
    int fd = mkstemp(temporary);
    if (fd < 0)
        return false;
    bool okay = !fchmod(fd, 0600);
    const char *data = json_object_to_json_string_ext(value, JSON_C_TO_STRING_PLAIN);
    size_t length = data ? strlen(data) : 0, written = 0;
    if (!data) okay = false;
    while (okay && written < length) {
        ssize_t count = write(fd, data + written, length - written);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) { okay = false; break; }
        written += (size_t)count;
    }
    if (okay && fsync(fd)) okay = false;
    if (close(fd)) okay = false;
    if (okay && rename(temporary, path)) okay = false;
    if (!okay) unlink(temporary);
    return okay;
}

static int file_lock(const char *name, bool nonblocking)
{
    char path[PATH_MAX];
    snprintf(path, sizeof(path), RUN "/%s.lock", name);
    int fd = open(path, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0)
        return -1;
    struct stat info;
    if (fstat(fd, &info) || !S_ISREG(info.st_mode) || info.st_uid != 0 || fchmod(fd, 0600)) {
        close(fd); return -1;
    }
    while (flock(fd, LOCK_EX | (nonblocking ? LOCK_NB : 0))) {
        if (errno == EINTR) continue;
        bool busy = errno == EWOULDBLOCK || errno == EAGAIN;
        close(fd);
        return busy ? -2 : -1;
    }
    return fd;
}

static bool snapshot(struct tv_snapshot *s)
{
    memset(s, 0, sizeof(*s));
    struct json_object *raw_settings = read_object(CONFIG "/settings.json");
    struct json_object *raw_runtime = read_object(RUN "/runtime-state.json");
    s->settings = tv_settings(raw_settings);
    s->runtime = raw_runtime ? tv_runtime(raw_runtime) : NULL;
    json_object_put(raw_settings); json_object_put(raw_runtime);
    s->lease = read_object(RUN "/lease.json");
    s->device = read_object(CONFIG "/device.json");
    s->cloud = read_object(RUN "/cloud.json");
    s->pair = read_object(RUN "/pair-poll.json");
    s->fleet = read_object(CONFIG "/fleet.json");
    if (s->settings && s->runtime && s->lease && s->device && s->cloud && s->pair && s->fleet)
        return true;
    tv_snapshot_free(s);
    return false;
}

static bool write_status(bool connected, const char *error)
{
    struct json_object *value = json_object_new_object();
    if (!value) return false;
    json_object_object_add(value, "connected", json_object_new_boolean(connected));
    json_object_object_add(value, "checked_at", json_object_new_double(epoch()));
    json_object_object_add(value, "error", error ? json_object_new_string(error) : NULL);
    bool okay = write_object(RUN "/status.json", value);
    json_object_put(value);
    return okay;
}

static struct ubus_context *bus_connect(void)
{
    struct ubus_context *context = ubus_connect(NULL);
    if (context) {
        int flags = fcntl(context->sock.fd, F_GETFD);
        if (flags >= 0) fcntl(context->sock.fd, F_SETFD, flags | FD_CLOEXEC);
    }
    return context;
}

static void receive_json(struct ubus_request *request, int type, struct blob_attr *message)
{
    (void)type;
    struct json_object **result = request->priv;
    if (!message || !result) return;
    char *raw = blobmsg_format_json(message, true);
    if (!raw) return;
    json_object_put(*result);
    *result = json_tokener_parse(raw);
    free(raw);
}

static bool process_alive(int64_t pid)
{
    if (pid <= 1 || pid > INT_MAX || kill((pid_t)pid, 0))
        return false;
    char path[80], command[8193];
    snprintf(path, sizeof(path), "/proc/%lld/cmdline", (long long)pid);
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t count = read(fd, command, sizeof(command) - 1);
    close(fd);
    if (count <= 0 || count == (ssize_t)sizeof(command) - 1 || command[count - 1] != '\0')
        return false;
    command[count] = '\0';
    const char *base = strrchr(command, '/');
    if (strcmp(base ? base + 1 : command, "xray")) return false;
    bool run = false, config = false;
    for (size_t position = strlen(command) + 1; position < (size_t)count;) {
        const char *argument = command + position;
        size_t length = strnlen(argument, (size_t)count - position);
        if (length >= (size_t)count - position) return false;
        run |= !strcmp(argument, "run");
        config |= !strcmp(argument, RUN "/xray.json");
        position += length + 1;
    }
    return run && config;
}

/* Return -1 for an unavailable bus, 0 for a positively stopped process, and 1
 * only for procd running=true plus a live matching Xray command line. */
static int service_running(void)
{
    struct ubus_context *context = bus_connect();
    if (!context) return -1;
    uint32_t id;
    struct blob_buf request = {0};
    struct json_object *reply = NULL;
    blob_buf_init(&request, 0);
    blobmsg_add_string(&request, "name", "teavpn-xray");
    int code = ubus_lookup_id(context, "service", &id);
    if (!code) code = ubus_invoke(context, id, "list", request.head, receive_json, &reply, 2000);
    blob_buf_free(&request);
    ubus_free(context);
    if (code || !json_object_is_type(reply, json_type_object)) { json_object_put(reply); return -1; }
    struct json_object *instances = tv_get(tv_get(reply, "teavpn-xray"), "instances");
    int running = 0;
    if (json_object_is_type(instances, json_type_object)) {
        json_object_object_foreach(instances, name, instance) {
            (void)name;
            struct json_object *value = tv_get(instance, "pid");
            if (json_object_is_type(tv_get(instance, "running"), json_type_boolean) &&
                json_object_get_boolean(tv_get(instance, "running")) &&
                json_object_is_type(value, json_type_int) && process_alive(json_object_get_int64(value))) {
                running = 1;
                break;
            }
        }
    }
    json_object_put(reply);
    return running;
}

struct curl_job {
    struct uloop_process process;
    struct uloop_timeout timeout;
    int output;
    int wait_status;
    bool completed;
    bool timed_out;
};

static void curl_timeout(struct uloop_timeout *timer)
{
    struct curl_job *job = container_of(timer, struct curl_job, timeout);
    job->timed_out = true;
    kill(job->process.pid, SIGKILL);
}

static void curl_complete(struct uloop_process *process, int status)
{
    struct curl_job *job = container_of(process, struct curl_job, process);
    job->wait_status = status;
    job->completed = true;
    child_pid = 0;
    uloop_timeout_cancel(&job->timeout);
    uloop_end();
}

static bool curl_probe(void)
{
    struct json_object *defaults = read_object(CONFIG "/defaults.json");
    struct json_object *probe_url = tv_get(defaults, "probe_url");
    const char *url = json_object_is_type(probe_url, json_type_string) ? json_object_get_string(probe_url) : NULL;
    if (!url || strncmp(url, "https://", 8) || strlen(url) > 2048 ||
        strlen(url) != (size_t)json_object_get_string_len(probe_url)) { json_object_put(defaults); return false; }
    int channel[2];
    if (pipe2(channel, O_CLOEXEC | O_NONBLOCK)) { json_object_put(defaults); return false; }
    if (uloop_init()) { close(channel[0]); close(channel[1]); json_object_put(defaults); return false; }
    struct curl_job job = { .output = channel[0], .process.cb = curl_complete,
        .timeout.cb = curl_timeout };
    pid_t parent = getpid(), pid = fork();
    if (!pid) {
        prctl(PR_SET_PDEATHSIG, SIGKILL);
        if (getppid() != parent) _exit(127);
        int null = open("/dev/null", O_RDWR);
        if (null < 0 || dup2(null, STDIN_FILENO) < 0 || dup2(null, STDERR_FILENO) < 0 ||
            dup2(channel[1], STDOUT_FILENO) < 0) _exit(127);
        close(channel[0]); close(channel[1]); if (null > 2) close(null);
        char *const arguments[] = { "/usr/bin/curl", "--disable", "--silent", "--output", "/dev/null",
            "--write-out", "%{http_code}", "--proxy", "socks5h://127.0.0.1:10808", "--max-time", "6",
            "--connect-timeout", "4", "--proto", "=https", "--", (char *)url, NULL };
        char *const environment[] = { "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C", NULL };
        execve(arguments[0], arguments, environment);
        _exit(127);
    }
    close(channel[1]);
    if (pid < 0) { close(channel[0]); uloop_done(); json_object_put(defaults); return false; }
    child_pid = pid;
    job.process.pid = pid;
    bool watcher = !uloop_process_add(&job.process) && !uloop_timeout_set(&job.timeout, 8000);
    if (watcher) uloop_run();
    if (!job.completed) {
        kill(pid, SIGKILL);
        while (waitpid(pid, &job.wait_status, 0) < 0 && errno == EINTR) {}
        uloop_process_delete(&job.process);
    }
    child_pid = 0;
    uloop_timeout_cancel(&job.timeout);
    char result[64] = {0};
    ssize_t count = read(channel[0], result, sizeof(result) - 1);
    close(channel[0]);
    uloop_done();
    json_object_put(defaults);
    if (count < 0 || count == (ssize_t)sizeof(result) - 1) return false;
    while (count > 0 && (result[count - 1] == '\n' || result[count - 1] == '\r' || result[count - 1] == ' ' || result[count - 1] == '\t'))
        result[--count] = '\0';
    size_t start = strspn(result, " \n\r\t");
    return watcher && job.completed && !job.timed_out && WIFEXITED(job.wait_status) &&
        WEXITSTATUS(job.wait_status) == 0 && !strcmp(result + start, "204");
}

static bool probe_task(void)
{
    struct tv_snapshot before = {0}, after = {0};
    int state_lock = file_lock("state", false);
    if (state_lock < 0) return false;
    bool okay = snapshot(&before);
    bool valid = okay && tv_valid_lease(&before, epoch());
    if (okay && !valid)
        okay = write_status(false, "VPN выключен или срок конфигурации истёк");
    close(state_lock);
    if (!okay || !valid) { tv_snapshot_free(&before); return okay; }
    int running = service_running();
    if (running < 0) {
        tv_snapshot_free(&before);
        return write_status(false, "Не удалось проверить службу VPN");
    }
    bool connected = running && curl_probe();
    state_lock = file_lock("state", false);
    if (state_lock < 0) { tv_snapshot_free(&before); return false; }
    okay = snapshot(&after);
    if (okay) {
        connected = connected && tv_probe_unchanged(&before, &after, epoch());
        if (!running) {
            json_object_object_add(after.runtime, "retryApplyAt", json_object_new_double(epoch()));
            okay = write_object(RUN "/runtime-state.json", after.runtime);
        }
        okay = write_status(connected, connected ? NULL : "Нет подтверждённого соединения через VPN") && okay;
    }
    close(state_lock);
    tv_snapshot_free(&before); tv_snapshot_free(&after);
    return okay;
}

static int probe_worker(const char *worker_id)
{
    struct sigaction action = { .sa_handler = deadline_signal };
    sigemptyset(&action.sa_mask);
    sigaction(SIGALRM, &action, NULL); sigaction(SIGTERM, &action, NULL); sigaction(SIGINT, &action, NULL);
    alarm(55);
    if (!private_runtime()) return 1;
    int worker_lock = file_lock("worker", true);
    if (worker_lock < 0) return worker_lock == -2 ? EXIT_BUSY : 1;
    const char *error = probe_task() ? NULL : "Не удалось выполнить задачу управления VPN";
    if (error) write_status(false, error);
    struct tv_snapshot current = {0};
    struct json_object *result = NULL;
    int state_lock = file_lock("state", false);
    if (state_lock >= 0) {
        if (snapshot(&current)) result = tv_deadlines(&current, epoch(), worker_id, error);
        close(state_lock);
    }
    if (!result) {
        result = json_object_new_object();
        if (result) {
            json_object_object_add(result, "task", json_object_new_string("probe"));
            json_object_object_add(result, "workerId", json_object_new_string(worker_id));
            json_object_object_add(result, "nextCloudAt", json_object_new_double(epoch() + 30));
            json_object_object_add(result, "leaseExpiresAt", NULL);
            json_object_object_add(result, "nextFleetAt", NULL);
            json_object_object_add(result, "retryApplyAt", json_object_new_double(epoch() + 5));
            json_object_object_add(result, "error", json_object_new_string("Состояние управления VPN недоступно"));
            json_object_object_add(result, "applied", json_object_new_boolean(false));
            json_object_object_add(result, "stopRequired", json_object_new_boolean(true));
        }
    }
    bool written = write_object(RUN "/worker-result.json", result);
    json_object_put(result); tv_snapshot_free(&current);
    close(worker_lock);
    alarm(0);
    return written ? 0 : 1;
}

struct native_daemon {
    struct ubus_context *context;
    struct ubus_request_data request;
    struct uloop_process process;
    struct uloop_timeout timeout;
    bool active;
    bool timed_out;
    uint32_t completed_probes;
    uint32_t last_probe_code;
    char executable[PATH_MAX];
};
static struct native_daemon daemon_state;

static int capabilities(struct ubus_context *context, struct ubus_object *object,
                        struct ubus_request_data *request, const char *method, struct blob_attr *message)
{
    (void)object; (void)method; (void)message;
    /* ubusd derives this ACL identity from SO_PEERCRED and overwrites the
     * forwarded request metadata. Never grant work through a non-root ACL. */
    if (!request->acl.user || strcmp(request->acl.user, "root"))
        return UBUS_STATUS_PERMISSION_DENIED;
    struct blob_buf reply = {0};
    blob_buf_init(&reply, 0);
    blobmsg_add_u32(&reply, "protocol", TEAVPND_PROTOCOL);
    blobmsg_add_u8(&reply, "nativeProbe", true);
    blobmsg_add_u8(&reply, "busy", daemon_state.active);
    blobmsg_add_u32(&reply, "completedProbes", daemon_state.completed_probes);
    blobmsg_add_u32(&reply, "lastProbeCode", daemon_state.last_probe_code);
    ubus_send_reply(context, request, reply.head);
    blob_buf_free(&reply);
    return 0;
}

static void daemon_timeout(struct uloop_timeout *timer)
{
    struct native_daemon *state = container_of(timer, struct native_daemon, timeout);
    state->timed_out = true;
    kill(state->process.pid, SIGKILL);
}

static void daemon_complete(struct uloop_process *process, int status)
{
    struct native_daemon *state = container_of(process, struct native_daemon, process);
    int code = state->timed_out ? 124 : WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
    state->completed_probes++;
    state->last_probe_code = (uint32_t)code;
    uloop_timeout_cancel(&state->timeout);
    struct blob_buf reply = {0};
    blob_buf_init(&reply, 0);
    blobmsg_add_u32(&reply, "code", (uint32_t)code);
    ubus_send_reply(state->context, &state->request, reply.head);
    blob_buf_free(&reply);
    ubus_complete_deferred_request(state->context, &state->request, 0);
    state->active = false;
}

enum { PROBE_WORKER_ID, __PROBE_MAX };
static const struct blobmsg_policy probe_policy[__PROBE_MAX] = {
    [PROBE_WORKER_ID] = { .name = "workerId", .type = BLOBMSG_TYPE_STRING },
};

static int request_probe(struct ubus_context *context, struct ubus_object *object,
                         struct ubus_request_data *request, const char *method, struct blob_attr *message)
{
    (void)object; (void)method;
    if (!request->acl.user || strcmp(request->acl.user, "root"))
        return UBUS_STATUS_PERMISSION_DENIED;
    struct blob_attr *values[__PROBE_MAX];
    if (!message) return UBUS_STATUS_INVALID_ARGUMENT;
    blobmsg_parse(probe_policy, __PROBE_MAX, values, blob_data(message), blob_len(message));
    const char *worker_id = values[PROBE_WORKER_ID] ? blobmsg_get_string(values[PROBE_WORKER_ID]) : NULL;
    if (!tv_worker_id(worker_id) || blobmsg_data_len(values[PROBE_WORKER_ID]) != strlen(worker_id) + 1)
        return UBUS_STATUS_INVALID_ARGUMENT;
    if (daemon_state.active) {
        struct blob_buf reply = {0};
        blob_buf_init(&reply, 0); blobmsg_add_u32(&reply, "code", EXIT_BUSY);
        ubus_send_reply(context, request, reply.head); blob_buf_free(&reply);
        return 0;
    }
    pid_t parent = getpid(), pid = fork();
    if (!pid) {
        prctl(PR_SET_PDEATHSIG, SIGKILL);
        if (getppid() != parent) _exit(127);
        char *const arguments[] = {daemon_state.executable, "--probe", "--worker-id", (char *)worker_id, NULL};
        char *const environment[] = {"PATH=/usr/sbin:/usr/bin:/sbin:/bin", NULL};
        execve(arguments[0], arguments, environment);
        _exit(127);
    }
    if (pid < 0) return UBUS_STATUS_UNKNOWN_ERROR;
    daemon_state.process.pid = pid;
    daemon_state.process.cb = daemon_complete;
    daemon_state.timeout.cb = daemon_timeout;
    if (uloop_process_add(&daemon_state.process) || uloop_timeout_set(&daemon_state.timeout, 60000)) {
        kill(pid, SIGKILL);
        while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
        uloop_process_delete(&daemon_state.process);
        return UBUS_STATUS_UNKNOWN_ERROR;
    }
    daemon_state.active = true;
    daemon_state.timed_out = false;
    ubus_defer_request(context, request, &daemon_state.request);
    return 0;
}

static const struct ubus_method native_methods[] = {
    UBUS_METHOD_TAG_NOARG("capabilities", capabilities, UBUS_TAG_PRIVATE),
    UBUS_METHOD_TAG("probe", request_probe, probe_policy, UBUS_TAG_PRIVATE),
};
static struct ubus_object_type native_type = UBUS_OBJECT_TYPE("teavpn.native", native_methods);
static struct ubus_object native_object = {
    .name = "teavpn.native", .type = &native_type,
    .methods = native_methods, .n_methods = ARRAY_SIZE(native_methods),
};

static void bus_lost(struct ubus_context *context)
{
    (void)context;
    /* procd restarts us and republishes on reconnect; never leave a ready
     * marker for a daemon whose local transport no longer exists. */
    uloop_end();
}

static int daemon_main(void)
{
    if (!private_runtime() || uloop_init()) return 1;
    ssize_t length = readlink("/proc/self/exe", daemon_state.executable, sizeof(daemon_state.executable) - 1);
    if (length <= 0 || length >= (ssize_t)sizeof(daemon_state.executable) - 1) { uloop_done(); return 1; }
    daemon_state.executable[length] = '\0';
    daemon_state.context = bus_connect();
    if (!daemon_state.context) { uloop_done(); return 1; }
    daemon_state.context->connection_lost = bus_lost;
    ubus_add_uloop(daemon_state.context);
    if (ubus_add_object(daemon_state.context, &native_object)) {
        ubus_free(daemon_state.context); uloop_done(); return 1;
    }
    struct json_object *ready = json_object_new_object();
    if (ready) {
        json_object_object_add(ready, "protocol", json_object_new_int(TEAVPND_PROTOCOL));
        json_object_object_add(ready, "pid", json_object_new_int((int)getpid()));
    }
    bool published = write_object(READY, ready);
    json_object_put(ready);
    if (published) uloop_run();
    if (daemon_state.active) {
        kill(daemon_state.process.pid, SIGKILL);
        while (waitpid(daemon_state.process.pid, NULL, 0) < 0 && errno == EINTR) {}
        uloop_process_delete(&daemon_state.process);
    }
    struct json_object *current = read_object(READY);
    if (json_object_get_int64(tv_get(current, "pid")) == getpid()) unlink(READY);
    json_object_put(current);
    ubus_remove_object(daemon_state.context, &native_object);
    ubus_free(daemon_state.context);
    uloop_done();
    return published ? 0 : 1;
}

static int call_probe(const char *worker_id)
{
    struct ubus_context *context = bus_connect();
    if (!context) return EXIT_UNAVAILABLE;
    uint32_t id;
    struct json_object *reply = NULL;
    int code = ubus_lookup_id(context, "teavpn.native", &id);
    if (!code) code = ubus_invoke(context, id, "capabilities", NULL, receive_json, &reply, 2000);
    double protocol = 0;
    bool compatible = !code && tv_number(tv_get(reply, "protocol"), &protocol) && protocol == TEAVPND_PROTOCOL &&
        json_object_get_boolean(tv_get(reply, "nativeProbe"));
    json_object_put(reply); reply = NULL;
    if (!compatible) { ubus_free(context); return EXIT_UNAVAILABLE; }
    struct blob_buf request = {0};
    blob_buf_init(&request, 0);
    blobmsg_add_string(&request, "workerId", worker_id);
    code = ubus_invoke(context, id, "probe", request.head, receive_json, &reply, 65000);
    blob_buf_free(&request); ubus_free(context);
    double result = 0;
    int exit_code = !code && tv_number(tv_get(reply, "code"), &result) && result >= 0 && result <= 255 && result == (int)result ?
        (int)result : EXIT_TRANSPORT;
    json_object_put(reply);
    return exit_code;
}

int main(int argc, char **argv)
{
    umask(0077);
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts("teavpnd 0.1.0 protocol=1");
        return 0;
    }
    if (geteuid() != 0) return 77;
    if (argc == 2 && !strcmp(argv[1], "--daemon")) return daemon_main();
    bool probe = argc >= 2 && !strcmp(argv[1], "--probe");
    bool client = argc >= 2 && !strcmp(argv[1], "--call-probe");
    const char *worker_id = getenv("TEAVPN_WORKER_ID");
    if (argc == 4 && !strcmp(argv[2], "--worker-id")) worker_id = argv[3];
    if ((!probe && !client) || (argc != 2 && argc != 4) || !tv_worker_id(worker_id)) return 64;
    return probe ? probe_worker(worker_id) : call_probe(worker_id);
}
