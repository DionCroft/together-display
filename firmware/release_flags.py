"""Stamp CI builds with their monotonic release sequence."""
import os

Import("env")

sequence = int(os.environ.get("TOGETHER_RELEASE_SEQUENCE", "0"))
if not 0 <= sequence <= 2**31 - 1:
    raise ValueError("Invalid Together Display release sequence")
env.Append(CPPDEFINES=[("TD_RELEASE_SEQUENCE", sequence)])
