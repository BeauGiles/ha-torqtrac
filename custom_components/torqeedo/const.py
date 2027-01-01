"""Constants for Torqeedo TorqTrac."""

from datetime import timedelta

DOMAIN = "torqeedo"

CONF_CONNECTION_ENABLED = "connection_enabled"
CONF_RECORDING = "recording"
CONF_KEEP_LAST = "keep_last_reading"
CONF_OUTING_END = "outing_end_minutes"

DEFAULT_KEEP_LAST = True
# Long enough to stop for lunch and carry on in the same outing
DEFAULT_OUTING_END = 90
CONF_QUIET_DAYS = "quiet_days"
CONF_STORAGE_LOW = "storage_low"
CONF_STORAGE_HIGH = "storage_high"
CONF_STORAGE_WEEKS = "storage_weeks"
DEFAULT_QUIET_DAYS = 14
# The Power 48-5000 manual: keep it between 20 % and 40 % in storage, and above 43 V
DEFAULT_STORAGE_LOW = 20
DEFAULT_STORAGE_HIGH = 40
LOW_VOLTS = 43.0
DEFAULT_STORAGE_WEEKS = 4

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
SIGNAL_OUTING = f"{DOMAIN}_outing_{{address}}"

# Seconds between entity updates. The motor sends about 2.5 messages a second, which
# would fill the history; the official app averages over about this long too.
UPDATE_INTERVAL = 4
# Seconds without a valid frame before the link is dropped and opened again
STALE_AFTER = 30
# Outings. A longer gap between messages than this is not filled in.
OUTING_MAX_GAP = 10
# GPS speeds below this are noise at a mooring and do not add distance
OUTING_MIN_KNOTS = 0.5
# An outing with less running than this is dropped, so a quick test does not replace the last one
OUTING_MIN_RUNNING = 30
OUTING_CHECK = timedelta(seconds=30)
OUTING_STORAGE_VERSION = 1
SAVE_HEARD_EVERY = timedelta(minutes=10)
# Outings that range and battery capacity are worked out from
RANGE_MIN_USED = 5  # %, as the battery level has no decimals
RANGE_MIN_DISTANCE = 0.2  # nautical miles
RANGE_OUTINGS = 20
HEALTH_MIN_USED = 10  # %
HEALTH_OUTINGS = 5

RECONNECT_MIN = 5
RECONNECT_MAX = 120
