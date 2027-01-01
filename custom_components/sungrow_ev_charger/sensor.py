"""The charger's status."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity

from .charger import STATUS
from .entity import ChargerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([StatusSensor(entry.runtime_data, "status")])


class StatusSensor(ChargerEntity, SensorEntity):
    """What the charger reports it is doing."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(STATUS.values())

    @property
    def native_value(self) -> str:
        return self.coordinator.data.status
