#!/usr/bin/env python3
"""Checks that the runtime offers all that the Windows DLLs require.
    check_features.py <horizon_dll_features.h> <manifest.json>"""
import json, re, sys
have = set(re.findall(r'"([^"]+)",', open(sys.argv[1]).read()))
files = json.load(open(sys.argv[2]))["files"]
need = {n for f in files for n in (f.get("requires") or {}).get("features", [])}
print(len(files), "files need", len(need), "features; missing:", sorted(need - have) or "none")
sys.exit(not need or bool(need - have))
