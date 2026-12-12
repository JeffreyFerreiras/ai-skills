#!/usr/bin/env python3
"""Launch the native helper-register command."""
import sys

sys.dont_write_bytecode = True
from native import launch

if __name__ == "__main__":
    launch("helper-register")
