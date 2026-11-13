#!/usr/bin/python3
"""Mutation/login entry point; dashboard reads are served by read-api.uc."""
import sys

sys.path.insert(0, "/usr/lib/teavpn")
from api import main

main()
