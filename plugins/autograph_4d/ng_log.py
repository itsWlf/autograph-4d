"""log() of the Node Graph modules (ng_*.py): the plugin's own log (ap_log.py), with a prefix
that tells the lines apart."""
from ap_log import log as _log


def log(text):
    _log("node graph: %s" % text)
