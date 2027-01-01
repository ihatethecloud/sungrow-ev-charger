# Sungrow EV Charger for Home Assistant

Local control of a Sungrow EV charger that is managed by a Sungrow hybrid
inverter, over Modbus TCP through the WiNet-S dongle. Written for an
SH6.0RS with an AC007E-01.

## Entities

| Entity | Purpose |
| --- | --- |
| Charging mode | ECO or Customized. Unknown while the app has set another mode. |
| Start time, End time | Customized mode's daily window. An end of 00:00 is midnight. |
| Charging current | Customized mode's current, 6 A up to the charger's rating. |
| Start charging, Stop charging | Start checks readiness first and reports an error if the car does not charge. |
| Ready to charge | Off when a charge cannot start; `blocked_by` lists why. |
| Status | What the charger reports. |
| Energy charged until now | Energy added in the current charge, in kWh. |

## Behaviour

- The inverter accepts times and current only in Customized mode. Set in ECO
  mode, they are kept until you select Customized (or Home Assistant restarts).
- Selecting Customized does not start a charge. A charge already running is
  resumed after the change.
- The window is a daily schedule: the inverter starts and stops charging at
  its ends by itself, also after you pressed Stop.
- In ECO mode the inverter decides when there is enough surplus.

## Install

Add this repository to the Marketplace (HACS) as a custom repository of type
Integration, download it, restart Home Assistant, and add **Sungrow EV Charger** under
Settings > Devices & services.

## Tests

    .venv/bin/pytest

Register meanings come from
[mkaiser's measurements](https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant/blob/main/doc/wallbox_registers.md).
