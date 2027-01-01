"""Constants for the Sungrow EV Charger integration."""

from datetime import timedelta

DOMAIN = "sungrow_ev_charger"
CONF_INVERTER_UNIT = "inverter_unit"
CONF_CHARGER_UNIT = "charger_unit"
# The dongle is CPU-limited and may fault when polled faster than every 10 s.
SCAN_INTERVAL = timedelta(seconds=30)
