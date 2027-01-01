from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.icon import async_get_icons
from homeassistant.helpers.translation import async_get_translations
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sungrow_ev_charger.charger import Charger
from custom_components.sungrow_ev_charger.const import DOMAIN
from custom_components.sungrow_ev_charger.modbus import ModbusClient

PRE = "sungrow_ev_charger"
BRAND = Path(__file__).parent.parent / "custom_components" / DOMAIN / "brand"


@pytest.fixture(autouse=True)
def fast():
    init = Charger.__init__

    def quick(self, *args, **kwargs):
        init(self, *args, **{**kwargs, "tick": 0})

    client_init = ModbusClient.__init__

    def quick_client(self, *args, **kwargs):
        client_init(self, *args, **{**kwargs, "pause": 0})

    with (
        patch.object(Charger, "__init__", quick),
        patch.object(ModbusClient, "__init__", quick_client),
    ):
        yield


def data(dongle):
    return {
        "host": "127.0.0.1",
        "port": dongle.port,
        "inverter_unit": 1,
        "charger_unit": 4,
    }


@pytest.fixture
async def entry(hass, dongle):
    entry = MockConfigEntry(domain=DOMAIN, data=data(dongle), title="Charger")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    if entry.state is ConfigEntryState.LOADED:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def call(hass, domain, service, entity, **extra):
    await hass.services.async_call(
        domain, service, {"entity_id": f"{domain}.{PRE}_{entity}", **extra}, True
    )


async def test_entities(hass, entry):
    got = {s.entity_id: s.state for s in hass.states.async_all()}
    assert got == {
        f"binary_sensor.{PRE}_ready_to_charge": "on",
        f"button.{PRE}_start_charging": "unknown",
        f"button.{PRE}_stop_charging": "unknown",
        f"number.{PRE}_charging_current": "24.0",
        f"select.{PRE}_charging_mode": "customized",
        f"sensor.{PRE}_status": "completed",
        f"sensor.{PRE}_energy_charged_until_now": "4.816",
        f"time.{PRE}_start_time": "00:30:00",
        f"time.{PRE}_end_time": "23:26:00",
    }


async def test_controls(hass, entry, dongle):
    await call(hass, "button", "press", "start_charging")
    assert hass.states.get(f"sensor.{PRE}_status").state == "charging"
    await call(hass, "button", "press", "stop_charging")
    await call(hass, "select", "select_option", "charging_mode", option="eco")
    await call(hass, "number", "set_value", "charging_current", value=12)
    await call(hass, "time", "set_value", "end_time", time="06:00:00")
    assert hass.states.get(f"number.{PRE}_charging_current").state == "12.0"
    assert dongle.inv[33544] == 240
    await call(hass, "select", "select_option", "charging_mode", option="customized")
    assert dongle.inv[33544] == 120
    assert hass.states.get(f"time.{PRE}_end_time").state == "06:00:00"


async def test_start_without_car_is_an_error(hass, entry, dongle):
    dongle.ev_in[21311] = 1190
    with pytest.raises(HomeAssistantError, match="car_not_connected"):
        await call(hass, "button", "press", "start_charging")
    state = hass.states.get(f"binary_sensor.{PRE}_ready_to_charge")
    assert state.state == "off"
    assert state.attributes["blocked_by"] == ["car_not_connected"]


async def test_mode_set_elsewhere_is_unknown(hass, entry, dongle):
    dongle.inv[33540] = 160
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(f"select.{PRE}_charging_mode").state == "unknown"


async def test_config_flow(hass, dongle):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    dongle.inv[33538] = 0x55
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], data(dongle)
    )
    assert result["errors"] == {"base": "not_linked"}
    dongle.inv[33538] = 161
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], data(dongle)
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(result["result"].entry_id)


async def test_icons(hass, entry, hass_client):
    icons = await async_get_icons(hass, "entity", [DOMAIN])
    strings = await async_get_translations(hass, "en", "entity", [DOMAIN])
    named = {tuple(k.split(".")[3:5]) for k in strings if k.endswith(".name")}
    assert {(d, k) for d, keys in icons[DOMAIN].items() for k in keys} == named

    assert await async_setup_component(hass, "brands", {})
    client = await hass_client()
    for image in ("icon.png", "icon@2x.png"):
        response = await client.get(f"/api/brands/integration/{DOMAIN}/{image}")
        assert response.status == 200
        assert await response.read() == (BRAND / image).read_bytes()
