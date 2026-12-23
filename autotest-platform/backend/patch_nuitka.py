"""Patch Nuitka: zig-linked DLL rejects BeginUpdateResource (error 22).

Manifest/version resources are optional for DLLs; degrade the failure to a
warning so onefile packaging can complete. Idempotent, safe to re-run.
"""
import os
import sys

import nuitka

pkg_dir = os.path.dirname(nuitka.__file__)
target = os.path.join(pkg_dir, 'utils', 'WindowsResources.py')
marker = 'Workaround: zig-linked PE files reject BeginUpdateResource'

with open(target, encoding='utf-8') as f:
    source = f.read()

if marker in source:
    print('Nuitka patch already applied')
    sys.exit(0)

old = """    _addResourceToFile()


class WindowsExecutableManifest(object):"""
new = """    try:
        _addResourceToFile()
    except SystemExit:
        # Workaround: zig-linked PE files reject BeginUpdateResource (error 22).
        # Manifest/version resources are optional for DLLs, so degrade to a warning.
        if target_filename.lower().endswith(".dll"):
            logger.warning(
                "Failed to add resources to DLL '%s', continuing without them (optional for DLLs)."
                % target_filename
            )
        else:
            raise


class WindowsExecutableManifest(object):"""

if old not in source:
    print('Nuitka source layout unexpected, patch skipped')
    sys.exit(1)

with open(target, 'w', encoding='utf-8') as f:
    f.write(source.replace(old, new))
print('Nuitka patch applied:', target)
