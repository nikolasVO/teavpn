#!/bin/sh
set -eu
export LC_ALL=C
export TZ=UTC
umask 022
python3 /tools/build.py --container
