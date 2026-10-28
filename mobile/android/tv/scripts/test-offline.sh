#!/usr/bin/env bash
set -euo pipefail
TV_ROOT=$(cd "$(dirname "$0")/.." && pwd)
TV_COMPILER=${KOTLINC:-$(command -v kotlinc || true)}
[[ -n "$TV_COMPILER" ]] || { echo 'Set KOTLINC to a Kotlin 2.1+ compiler, or run ./gradlew :tv:testDebugUnitTest.' >&2; exit 1; }
TV_KOTLIN_DIR=$(cd "$(dirname "$TV_COMPILER")/.." && pwd)
TV_COROUTINES=${COROUTINES_JAR:-$TV_KOTLIN_DIR/lib/kotlinx-coroutines-core-jvm.jar}
[[ -f "$TV_COROUTINES" ]] || { echo 'Set COROUTINES_JAR to an existing coroutines-core JVM JAR.' >&2; exit 1; }
TV_OUTPUT=$(mktemp -d)
trap 'rm -rf "$TV_OUTPUT"' EXIT
"$TV_COMPILER" "$TV_ROOT"/../core/src/main/kotlin/app/teavpn/core/*.kt \
  "$TV_ROOT/src/main/java/app/teavpn/tv/TvSession.kt" "$TV_ROOT/verification/TvChecks.kt" \
  -cp "$TV_COROUTINES" -include-runtime -d "$TV_OUTPUT/checks.jar"
java -cp "$TV_OUTPUT/checks.jar:$TV_COROUTINES" app.teavpn.tv.verification.TvChecksKt
