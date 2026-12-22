"""Qualification-only fixed diagnostic, invoked with no arguments."""
import os
import sys

if len(sys.argv) != 1 or os.getuid() != 994 or os.geteuid() != 994:
    raise SystemExit(77)
print("RYZ3N_V6_35_FIXED_DIAGNOSTIC")
print("UID=994")
