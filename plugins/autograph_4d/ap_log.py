"""Plugin log: qWarning (lands in Autograph.log) plus a file of the plugin's own.

print() is shown nowhere inside Autograph, and Autograph.log can lose its tail in a crash.
The file is %LOCALAPPDATA%\\Maxon\\Autograph-autograph_4d.log, started fresh each session.
"""
import datetime
import os

from PySide6.QtCore import qWarning

_PLUGIN = os.path.basename(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Maxon")
LOG_FILE = os.path.join(DATA_DIR, "Autograph-%s.log" % _PLUGIN)
try:
    open(LOG_FILE, "w", encoding="utf-8").close()
except OSError:
    LOG_FILE = None


def log(text):
    """Write one line to Autograph.log (as a Qt warning, the only level that is always kept) and
    to the plugin's own file. Never raises: logging must not be what breaks a panel."""
    qWarning("[%s] %s" % (_PLUGIN, text))
    if LOG_FILE:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("%s %s\n" % (datetime.datetime.now().strftime("%H:%M:%S"), text))
        except OSError:
            pass
