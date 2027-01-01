"""Start and stop buttons."""

from homeassistant.components.button import ButtonEntity

from .entity import ChargerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [StartButton(coordinator, "start"), StopButton(coordinator, "stop")]
    )


class StartButton(ChargerEntity, ButtonEntity):
    """Start charging, if the charger is ready."""

    async def async_press(self) -> None:
        await self.coordinator.async_command(self.coordinator.charger.start())


class StopButton(ChargerEntity, ButtonEntity):
    """Stop charging."""

    async def async_press(self) -> None:
        await self.coordinator.async_command(self.coordinator.charger.stop())
