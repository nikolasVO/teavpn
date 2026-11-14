#!/usr/bin/python3 -I
"""Exact forced command for a dedicated, restricted monitor SSH identity."""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, '/usr/local/lib/teavpn')
from service_probe.egress import main
main()
