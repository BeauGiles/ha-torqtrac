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
STATUS_NO_DATA = "no_data"  # connected, but nothing valid arrived
STATUS_LISTEN_ONLY = "listen_only"  # heard, but only by scanners that cannot connect
STATUS_NOT_FOUND = "not_found"
STATUSES = [
    STATUS_OFF,
    STATUS_CONNECTING,
    STATUS_CONNECTED,
    STATUS_FAILED,
    STATUS_NO_DATA,
    STATUS_LISTEN_ONLY,
    STATUS_NOT_FOUND,
]

SIGNAL_UPDATE = f"{DOMAIN}_update_{{address}}"

# Seconds between entity updates. The motor sends about 2.5 messages a second, which
# would fill the history; the official app averages over about this long too.
UPDATE_INTERVAL = 4
# Seconds without a valid frame before the link is dropped and opened again
STALE_AFTER = 30
RECONNECT_MIN = 5
RECONNECT_MAX = 120
