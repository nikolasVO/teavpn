#define _GNU_SOURCE
#include "policy.h"

#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

struct json_object *tv_get(struct json_object *object, const char *name)
{
    struct json_object *value = NULL;
    if (json_object_is_type(object, json_type_object))
        json_object_object_get_ex(object, name, &value);
    return value;
}

bool tv_truth(struct json_object *value)
{
    if (!value)
        return false;
    switch (json_object_get_type(value)) {
    case json_type_boolean: return json_object_get_boolean(value);
    case json_type_int: return json_object_get_int64(value) != 0;
    case json_type_double: return json_object_get_double(value) != 0;
    case json_type_string: return json_object_get_string_len(value) != 0;
    case json_type_array: return json_object_array_length(value) != 0;
    case json_type_object: return json_object_object_length(value) != 0;
    default: return false;
    }
}

bool tv_number(struct json_object *value, double *number)
{
    if (!json_object_is_type(value, json_type_int) &&
        !json_object_is_type(value, json_type_double))
        return false;
    double parsed = json_object_get_double(value);
    if (!isfinite(parsed))
        return false;
    if (number)
        *number = parsed;
    return true;
}

bool tv_string_equal(struct json_object *value, const char *expected)
{
    return json_object_is_type(value, json_type_string) && expected &&
        (size_t)json_object_get_string_len(value) == strlen(expected) &&
        !strcmp(json_object_get_string(value), expected);
}

static int digits(const char *text, size_t offset, size_t length)
{
    int value = 0;
    for (size_t i = offset; i < offset + length; i++) {
        if (!isdigit((unsigned char)text[i]))
            return -1;
        value = value * 10 + text[i] - '0';
    }
    return value;
}

/* Server ISO timestamps must carry a timezone. Invalid calendar dates never
 * become normalized future leases through timegm(). Fractional seconds and
 * timezone offsets are retained; a malformed date fails closed. */
double tv_timestamp(struct json_object *value)
{
    if (!json_object_is_type(value, json_type_string))
        return 0;
    const char *s = json_object_get_string(value);
    size_t n = (size_t)json_object_get_string_len(value);
    if (n < 20 || n > 64 || strlen(s) != n || s[4] != '-' || s[7] != '-' ||
        (s[10] != 'T' && s[10] != 't' && s[10] != ' ') || s[13] != ':' || s[16] != ':')
        return 0;
    int year = digits(s, 0, 4), month = digits(s, 5, 2), day = digits(s, 8, 2);
    int hour = digits(s, 11, 2), minute = digits(s, 14, 2), second = digits(s, 17, 2);
    if (year < 1 || month < 1 || month > 12 || day < 1 || day > 31 ||
        hour < 0 || hour > 23 || minute < 0 || minute > 59 || second < 0 || second > 59)
        return 0;
    size_t position = 19;
    double fraction = 0, scale = 0.1;
    if (s[position] == '.' || s[position] == ',') {
        position++;
        size_t start = position;
        while (position < n && isdigit((unsigned char)s[position])) {
            fraction += (s[position++] - '0') * scale;
            scale *= 0.1;
        }
        if (position == start)
            return 0;
    }
    int offset = 0;
    if (position + 1 == n && s[position] == 'Z') {
        position++;
    } else if (position + 6 == n && (s[position] == '+' || s[position] == '-') && s[position + 3] == ':') {
        int oh = digits(s, position + 1, 2), om = digits(s, position + 4, 2);
        if (oh < 0 || oh > 23 || om < 0 || om > 59)
            return 0;
        offset = (oh * 60 + om) * 60 * (s[position] == '+' ? 1 : -1);
        position += 6;
    } else {
        return 0;
    }
    if (position != n)
        return 0;
    struct tm parsed = { .tm_year = year - 1900, .tm_mon = month - 1,
        .tm_mday = day, .tm_hour = hour, .tm_min = minute, .tm_sec = second };
    time_t result = timegm(&parsed);
    if (parsed.tm_year != year - 1900 || parsed.tm_mon != month - 1 || parsed.tm_mday != day ||
        parsed.tm_hour != hour || parsed.tm_min != minute || parsed.tm_sec != second)
        return 0;
    return (double)result + fraction - offset;
}

bool tv_worker_id(const char *id)
{
    size_t n = id ? strlen(id) : 0;
    if (!n || n > TEAVPND_WORKER_ID_MAX)
        return false;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = id[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
              (c >= '0' && c <= '9') || c == ':' || c == '.' || c == '_' || c == '-'))
            return false;
    }
    return true;
}

bool tv_confirmed_no_access(const struct tv_snapshot *s, double now)
{
    struct json_object *sub = tv_get(s->cloud, "subscription");
    double expiry = tv_timestamp(tv_get(sub, "expires_at"));
    return tv_string_equal(tv_get(s->cloud, "access_rejected"), "revoked") ||
        tv_string_equal(tv_get(s->cloud, "access_rejected"), "denied") ||
        tv_string_equal(tv_get(sub, "status"), "unpaid") || (expiry != 0 && expiry <= now);
}

bool tv_portal_required(const struct tv_snapshot *s, double now)
{
    bool enabled = tv_truth(tv_get(s->settings, "enabled"));
    if (!enabled && tv_truth(tv_get(s->settings, "allow_vpn_direct")))
        return false;
    if (!tv_truth(tv_get(s->device, "access_token")) || tv_confirmed_no_access(s, now))
        return true;
    struct json_object *sub = tv_get(s->cloud, "subscription");
    struct json_object *present = NULL;
    if (json_object_object_get_ex(s->cloud, "subscription", &present) &&
        !json_object_is_type(present, json_type_object))
        return true;
    struct json_object *expires = tv_get(sub, "expires_at");
    double expiry = tv_timestamp(expires);
    if (tv_string_equal(tv_get(sub, "status"), "active") && (!tv_truth(expires) || expiry > now))
        return false;
    double deadline = tv_timestamp(tv_get(s->lease, "valid_until"));
    return !(enabled && json_object_equal(tv_get(s->lease, "country"), tv_get(s->settings, "country")) &&
        now < deadline && deadline <= now + 960);
}

bool tv_valid_lease(const struct tv_snapshot *s, double now)
{
    double deadline = tv_timestamp(tv_get(s->lease, "valid_until"));
    return tv_truth(tv_get(s->settings, "enabled")) &&
        json_object_equal(tv_get(s->lease, "country"), tv_get(s->settings, "country")) &&
        now < deadline && deadline <= now + 960 && !tv_portal_required(s, now);
}

struct json_object *tv_settings(struct json_object *raw)
{
    if (!json_object_is_type(raw, json_type_object))
        return NULL;
    struct json_object *settings = json_object_new_object();
    if (!settings)
        return NULL;
    json_object_object_add(settings, "enabled", json_object_new_boolean(false));
    json_object_object_add(settings, "country", NULL);
    json_object_object_add(settings, "bypass_domains", json_object_new_array());
    json_object_object_add(settings, "allow_vpn_direct", json_object_new_boolean(false));
    json_object_object_foreach(raw, key, value) {
        json_object_object_add(settings, key, json_object_get(value));
    }
    return settings;
}

struct json_object *tv_runtime(struct json_object *raw)
{
    double version;
    if (json_object_is_type(raw, json_type_object) && tv_number(tv_get(raw, "version"), &version) && version == 1)
        return json_object_get(raw);
    struct json_object *state = json_object_new_object();
    if (state)
        json_object_object_add(state, "version", json_object_new_int(1));
    return state;
}

static void optional_number(struct json_object *object, const char *key, bool exists, double value)
{
    json_object_object_add(object, key, exists ? json_object_new_double(value) : NULL);
}

struct json_object *tv_deadlines(const struct tv_snapshot *s, double now,
                                const char *worker_id, const char *error)
{
    struct json_object *result = json_object_new_object();
    if (!result)
        return NULL;
    double cloud = 0, value = 0;
    bool has_cloud = false;
    if (tv_truth(tv_get(s->device, "device_code")) && tv_number(tv_get(s->device, "expires_at"), &value) && value > now) {
        has_cloud = true;
        cloud = tv_number(tv_get(s->pair, "next_poll"), &value) && value != 0 ? value : now;
    } else if (tv_truth(tv_get(s->device, "access_token"))) {
        has_cloud = true;
        cloud = tv_number(tv_get(s->cloud, "refresh_at"), &value) && value != 0 ? value : now;
        if (tv_truth(tv_get(s->settings, "enabled")) && !tv_confirmed_no_access(s, now) &&
            (!json_object_equal(tv_get(s->cloud, "config_country"), tv_get(s->settings, "country")) ||
             !tv_valid_lease(s, now)))
            cloud = now;
    }
    if (!has_cloud && tv_portal_required(s, now)) {
        has_cloud = true;
        cloud = now + 300;
    }
    if (has_cloud && tv_number(tv_get(s->runtime, "cloudRetryAt"), &value) && value > now && value > cloud)
        cloud = value;
    json_object_object_add(result, "task", json_object_new_string("probe"));
    json_object_object_add(result, "workerId", json_object_new_string(worker_id));
    optional_number(result, "nextCloudAt", has_cloud, cloud);
    double deadline = tv_truth(tv_get(s->settings, "enabled")) ? tv_timestamp(tv_get(s->lease, "valid_until")) : 0;
    optional_number(result, "leaseExpiresAt", deadline != 0, deadline);
    bool fleet = tv_truth(s->fleet);
    double fleet_at = tv_number(tv_get(s->runtime, "nextFleetAt"), &value) && value != 0 ? value : now;
    optional_number(result, "nextFleetAt", fleet, fleet_at);
    bool retry = tv_number(tv_get(s->runtime, "retryApplyAt"), &value);
    optional_number(result, "retryApplyAt", retry, value);
    json_object_object_add(result, "error", error ? json_object_new_string(error) : NULL);
    json_object_object_add(result, "applied", json_object_new_boolean(false));
    json_object_object_add(result, "stopRequired", json_object_new_boolean(
        tv_truth(tv_get(s->settings, "enabled")) && !tv_valid_lease(s, now)));
    return result;
}

bool tv_probe_unchanged(const struct tv_snapshot *before,
                        const struct tv_snapshot *after, double now)
{
    return json_object_equal(tv_get(before->runtime, "fingerprint"), tv_get(after->runtime, "fingerprint")) &&
        json_object_equal(before->settings, after->settings) && json_object_equal(before->lease, after->lease) &&
        tv_valid_lease(after, now);
}

void tv_snapshot_free(struct tv_snapshot *s)
{
    json_object_put(s->settings); json_object_put(s->lease); json_object_put(s->device);
    json_object_put(s->cloud); json_object_put(s->runtime); json_object_put(s->pair); json_object_put(s->fleet);
    memset(s, 0, sizeof(*s));
}
