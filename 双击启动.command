#!/bin/bash
cd "$(dirname "$0")" && P=venv/bin/python; [ -x "$P" ] || P=python3; exec "$P" iphone_scan.py
