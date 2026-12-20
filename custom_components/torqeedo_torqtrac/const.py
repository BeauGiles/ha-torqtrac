"""Constants for Torqeedo TorqTrac."""

from datetime import timedelta

DOMAIN = "torqeedo_torqtrac"

CONF_CONNECTION_ENABLED = "connection_enabled"
CONF_RECORDING = "recording"

# Two files of up to this size are kept, at about 2.3 MB an hour
RECORDING_MAX_BYTES = 20_000_000
RECORDING_FLUSH = timedelta(seconds=30)

# Connection status sensor states
STATUS_OFF = "off"
STATUS_CONNECTING = "connecting"
STATUS_CONNECTED = "connected"
STATUS_FAILED = "failed"
STATUS_LISTEN_ONLY = "listen_only"  # heard, but only by scanners that cannot connect
STATUS_NOT_FOUND = "not_found"
STATUSES = [
    STATUS_OFF,
    STATUS_CONNECTING,
    STATUS_CONNECTED,
    STATUS_FAILED,
    STATUS_LISTEN_ONLY,
    STATUS_NOT_FOUND,
]

SIGNAL_UPDATE = f"{DOMAIN}_update_{{address}}"

# Seconds without a valid frame before entities go unavailable (link still up)
STALE_AFTER = 30
RECONNECT_MIN = 5
RECONNECT_MAX = 120
