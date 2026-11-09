#!/usr/bin/env bash
# Router views share the main app components; typecheck the complete SwiftUI tree.
set -euo pipefail
exec bash "$(cd "$(dirname "$0")" && pwd)/typecheck-ui-macos.sh"
