"""Whether a charge can be started."""

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity

from .entity import ChargerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([ReadySensor(entry.runtime_data, "ready")])


class ReadySensor(ChargerEntity, BinarySensorEntity):
    """On when nothing prevents a charge from starting."""

    @property
    def is_on(self) -> bool:
        return not self.coordinator.data.blockers

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"blocked_by": self.coordinator.data.blockers}
