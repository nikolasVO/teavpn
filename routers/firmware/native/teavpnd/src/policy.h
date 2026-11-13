#ifndef TEAVPND_POLICY_H
#define TEAVPND_POLICY_H

#include <stdbool.h>
#include <json-c/json.h>

#define TEAVPND_PROTOCOL 1
#define TEAVPND_WORKER_ID_MAX 192

struct tv_snapshot {
    struct json_object *settings;
    struct json_object *lease;
    struct json_object *device;
    struct json_object *cloud;
    struct json_object *runtime;
    struct json_object *pair;
    struct json_object *fleet;
};

struct json_object *tv_get(struct json_object *object, const char *name);
bool tv_truth(struct json_object *value);
bool tv_number(struct json_object *value, double *number);
bool tv_string_equal(struct json_object *value, const char *expected);
double tv_timestamp(struct json_object *value);
bool tv_worker_id(const char *id);
bool tv_portal_required(const struct tv_snapshot *snapshot, double now);
bool tv_valid_lease(const struct tv_snapshot *snapshot, double now);
bool tv_confirmed_no_access(const struct tv_snapshot *snapshot, double now);
struct json_object *tv_settings(struct json_object *raw);
struct json_object *tv_runtime(struct json_object *raw);
struct json_object *tv_deadlines(const struct tv_snapshot *snapshot, double now,
                                const char *worker_id, const char *error);
bool tv_probe_unchanged(const struct tv_snapshot *before,
                        const struct tv_snapshot *after, double now);
void tv_snapshot_free(struct tv_snapshot *snapshot);

#endif
