"""Writing the plugin's own files (the preset stores) without ever losing what was in them.

Opening a file for writing empties it first. When the write then fails half way (the disk is
full, Autograph is closed in that instant, a value cannot be written as JSON), an empty or cut
off file is left, and with it every preset the user had. write_json therefore writes the text
to a temporary file beside the real one and lets that take the real file's place in one step,
which the system either does completely or not at all.
"""
import json
import os


def write_json(path, data):
    """Write `data` as JSON to `path`. On any failure the file at `path` is as it was before,
    and the error is raised for the caller to report (OSError from the file system, TypeError
    or ValueError from a value JSON cannot hold)."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())        # on the disk before it replaces the old file
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
