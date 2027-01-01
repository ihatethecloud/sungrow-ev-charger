"""The charging current of customized mode."""

from homeassistant.components.number import NumberDeviceClass, NumberEntity
from homeassistant.const import UnitOfElectricCurrent

from .charger import MIN_AMPS
from .entity import ChargerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([CurrentNumber(entry.runtime_data, "current")])


class CurrentNumber(ChargerEntity, NumberEntity):
    """Current in amperes, from 6 A to the charger's rating."""

    _attr_device_class = NumberDeviceClass.CURRENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_native_min_value = MIN_AMPS
    _attr_native_step = 1

    @property
    def native_max_value(self) -> float:
        return self.coordinator.data.rated_amps

    @property
    def native_value(self) -> float:
        pending = self.coordinator.charger.pending_amps
        return self.coordinator.data.amps if pending is None else pending

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_command(self.coordinator.charger.set_amps(value))
