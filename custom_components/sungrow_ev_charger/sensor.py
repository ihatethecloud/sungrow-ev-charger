"""The charger's status and the energy of the current charge."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy

from .charger import STATUS
from .entity import ChargerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            StatusSensor(coordinator, "status"),
            SessionEnergySensor(coordinator, "session_energy"),
        ]
    )


class StatusSensor(ChargerEntity, SensorEntity):
    """What the charger reports it is doing."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(STATUS.values())

    @property
    def native_value(self) -> str:
        return self.coordinator.data.status


class SessionEnergySensor(ChargerEntity, SensorEntity):
    """Energy added in the current charge; restarts at zero with the next one."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.WATT_HOUR
    _attr_suggested_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2

    @property
    def native_value(self) -> int:
        return self.coordinator.data.session_wh
