#define _GNU_SOURCE
#include "policy.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static struct json_object *object_or_empty(struct json_object *parent, const char *key)
{
    struct json_object *value = tv_get(parent, key);
    return json_object_is_type(value, json_type_object) ? json_object_get(value) : json_object_new_object();
}

static bool load_snapshot(struct json_object *input, struct tv_snapshot *snapshot)
{
    struct json_object *settings = object_or_empty(input, "settings");
    struct json_object *runtime = object_or_empty(input, "runtime");
    snapshot->settings = tv_settings(settings);
    snapshot->runtime = tv_runtime(runtime);
    json_object_put(settings); json_object_put(runtime);
    snapshot->lease = object_or_empty(input, "lease");
    snapshot->device = object_or_empty(input, "device");
    snapshot->cloud = object_or_empty(input, "cloud");
    snapshot->pair = object_or_empty(input, "pair");
    snapshot->fleet = object_or_empty(input, "fleet");
    return snapshot->settings && snapshot->runtime && snapshot->lease && snapshot->device &&
        snapshot->cloud && snapshot->pair && snapshot->fleet;
}

static struct json_object *one_fixture(struct json_object *input)
{
    struct json_object *output = NULL;
    struct tv_snapshot before = {0}, after = {0};
    double now;
    if (!json_object_is_type(input, json_type_object) || !tv_number(tv_get(input, "now"), &now) ||
        !load_snapshot(input, &before))
        goto done;
    output = json_object_new_object();
    if (!output) goto done;
    json_object_object_add(output, "validLease", json_object_new_boolean(tv_valid_lease(&before, now)));
    json_object_object_add(output, "portalRequired", json_object_new_boolean(tv_portal_required(&before, now)));
    json_object_object_add(output, "confirmedNoAccess", json_object_new_boolean(tv_confirmed_no_access(&before, now)));
    struct json_object *worker_id = tv_get(input, "workerId");
    const char *id = json_object_is_type(worker_id, json_type_string) ? json_object_get_string(worker_id) : "fixture-1";
    bool valid_id = tv_worker_id(id) && (!worker_id ||
        strlen(id) == (size_t)json_object_get_string_len(worker_id));
    json_object_object_add(output, "workerIdValid", json_object_new_boolean(valid_id));
    json_object_object_add(output, "deadlines", valid_id ? tv_deadlines(&before, now, id, NULL) : NULL);
    json_object_object_add(output, "timestamp", json_object_new_double(tv_timestamp(tv_get(input, "timestamp"))));
    struct json_object *next = tv_get(input, "after");
    if (json_object_is_type(next, json_type_object) && load_snapshot(next, &after))
        json_object_object_add(output, "unchanged", json_object_new_boolean(tv_probe_unchanged(&before, &after, now)));
done:
    tv_snapshot_free(&before); tv_snapshot_free(&after);
    return output;
}

static int self_test(void)
{
    struct json_object *date = json_object_new_string("2027-01-15T08:00:00Z");
    bool valid = tv_timestamp(date) == 1800000000 && tv_worker_id("boot-id:20.1:12") &&
        !tv_worker_id("invalid\nworker") && !tv_worker_id("");
    json_object_put(date);
    return valid ? 0 : 1;
}

int main(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--self-test")) return self_test();
    if (argc != 1) return 64;
    char *buffer = malloc(1024 * 1024 + 1);
    if (!buffer) return 1;
    size_t length = fread(buffer, 1, 1024 * 1024 + 1, stdin);
    if (!length || length > 1024 * 1024 || ferror(stdin)) { free(buffer); return 2; }
    buffer[length] = '\0';
    struct json_tokener *parser = json_tokener_new_ex(48);
    if (!parser) { free(buffer); return 1; }
    json_tokener_set_flags(parser, JSON_TOKENER_STRICT | JSON_TOKENER_VALIDATE_UTF8);
    struct json_object *input = json_tokener_parse_ex(parser, buffer, (int)length + 1);
    bool valid = json_tokener_get_error(parser) == json_tokener_success;
    json_tokener_free(parser); free(buffer);
    if (!valid) { json_object_put(input); return 2; }
    struct json_object *output;
    if (json_object_is_type(input, json_type_array)) {
        output = json_object_new_array();
        size_t count = json_object_array_length(input);
        if (!output || count > 1024) { json_object_put(output); json_object_put(input); return 2; }
        for (size_t i = 0; i < count; i++) {
            struct json_object *value = one_fixture(json_object_array_get_idx(input, i));
            if (!value) { json_object_put(output); json_object_put(input); return 2; }
            json_object_array_add(output, value);
        }
    } else {
        output = one_fixture(input);
    }
    json_object_put(input);
    if (!output) return 2;
    puts(json_object_to_json_string_ext(output, JSON_C_TO_STRING_PLAIN));
    json_object_put(output);
    return 0;
}
