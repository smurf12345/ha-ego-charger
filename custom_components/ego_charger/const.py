"""Constants."""
from datetime import timedelta

DOMAIN = "ego_charger"
CONF_MODE = "mode"
CONF_ONLY_EGO = "only_ego"
MODE_DIRECT = "direct"
MODE_BROKER = "broker"
DEFAULT_PORT = 8883

# The charger reports every 5 minutes, and logs in again every 48 minutes. Two missed reports
# mean it is really gone.
OFFLINE_AFTER = timedelta(minutes=12)

EVENT_INSERTED = "battery_inserted"
EVENT_FINISHED = "charge_finished"
