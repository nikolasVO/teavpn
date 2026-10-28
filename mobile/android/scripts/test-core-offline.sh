#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
KOTLINC=${KOTLINC:-$(command -v kotlinc || true)}
[[ -n "$KOTLINC" ]] || { echo 'Install Kotlin compiler (1.9+), or run ./gradlew :core:test.' >&2; exit 1; }
KOTLIN_HOME=${KOTLIN_HOME:-$(cd "$(dirname "$KOTLINC")/.." && pwd)}
COROUTINES_JAR=${COROUTINES_JAR:-$KOTLIN_HOME/lib/kotlinx-coroutines-core-jvm.jar}
[[ -f "$COROUTINES_JAR" ]] || { echo 'Set COROUTINES_JAR to an existing kotlinx-coroutines-core-jvm JAR.' >&2; exit 1; }
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
"$KOTLINC" "$ROOT"/core/src/main/kotlin/app/teavpn/core/*.kt "$ROOT/verification/CoreChecks.kt" \
  -cp "$COROUTINES_JAR" -include-runtime -d "$OUT/checks.jar"
java -cp "$OUT/checks.jar:$COROUTINES_JAR" app.teavpn.verification.CoreChecksKt
