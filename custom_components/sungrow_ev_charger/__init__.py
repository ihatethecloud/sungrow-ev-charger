"""Local control of a Sungrow EV charger managed by a hybrid inverter."""

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant

from .charger import Charger
from .const import CONF_CHARGER_UNIT, CONF_INVERTER_UNIT
from .coordinator import ChargerConfigEntry, ChargerCoordinator
from .modbus import ModbusClient

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.TIME,
]


async def async_setup_entry(hass: HomeAssistant, entry: ChargerConfigEntry) -> bool:
    client = ModbusClient(entry.data[CONF_HOST], entry.data[CONF_PORT])
    charger = Charger(
        client, entry.data[CONF_INVERTER_UNIT], entry.data[CONF_CHARGER_UNIT]
    )
    coordinator = ChargerCoordinator(hass, entry, charger)
    entry.async_on_unload(client.close)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ChargerConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
