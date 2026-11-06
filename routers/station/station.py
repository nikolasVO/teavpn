#!/usr/bin/env python3
"""Portable entry point. Never pass passwords or enrollment codes in arguments."""
from teavpn_station.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
