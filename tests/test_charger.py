import asyncio
from datetime import datetime, time

import pytest

from custom_components.sungrow_ev_charger.charger import (
    MODE_CUSTOM,
    MODE_ECO,
    ChargerError,
    decode_window,
    encode_window,
)
from custom_components.sungrow_ev_charger.modbus import ModbusError

NOW = datetime(2027, 1, 1, 23, 45)
REAL = [17672, 27448, 34696, 27449]


def test_window_matches_the_real_inverter():
    assert decode_window(REAL) == (time(0, 30), time(23, 26))
    assert encode_window(time(0, 30), time(23, 26), NOW) == REAL


def test_window_until_midnight_and_invalid():
    words = encode_window(time(22), time(0), NOW)
    assert decode_window(words) == (time(22), time(0))
    with pytest.raises(ChargerError, match="end_before_start"):
        encode_window(time(10), time(9), NOW)
    assert decode_window([0, 0, 0, 0]) is None


async def test_session_energy_above_16_bits(charger, dongle):
    dongle.ev_in.update({21309: 4464, 21310: 1})
    assert (await charger.read()).session_wh == 70000


async def test_start_and_stop(charger, dongle):
    await charger.start()
    assert (await charger.read()).charging
    await charger.stop()
    assert not (await charger.read()).enabled
    assert dongle.writes == [(33539, 0xAA), (33539, 0x55)]


@pytest.mark.parametrize(
    ("bank", "register", "value", "reason"),
    [
        ("ev_in", 21311, 1190, "car_not_connected"),
        ("ev_in", 21311, 0, "no_pilot_signal"),
        ("ev_in", 21316, 9, "charger_fault"),
        ("ev_in", 21316, 8, "charger_disabled"),
        ("ev_hold", 21210, 0, "charger_disabled"),
        ("inv", 33538, 0x55, "not_linked_to_inverter"),
    ],
)
async def test_start_writes_nothing_when_not_ready(
    charger, dongle, bank, register, value, reason
):
    getattr(dongle, bank)[register] = value
    with pytest.raises(ChargerError) as err:
        await charger.start()
    assert err.value.placeholders["reasons"] == reason
    assert dongle.writes == []


async def test_start_reports_a_car_that_declines(charger, dongle):
    dongle.car_accepts = False
    with pytest.raises(ChargerError, match="did_not_start") as err:
        await charger.start()
    assert err.value.placeholders["status"] == "suspended_by_car"
    dongle.inv[33540] = MODE_ECO
    await charger.start()  # waiting for surplus is normal in ECO


async def test_stop_works_while_start_waits(charger, dongle):
    dongle.car_accepts = False
    charger._tick = 0.02
    start = asyncio.create_task(charger.start())
    await asyncio.sleep(0.1)
    await charger.stop()
    with pytest.raises(ChargerError, match="did_not_start"):
        await start
    assert dongle.writes[-1] == (33539, 0x55)


async def test_settings_wait_for_customized_mode(charger, dongle):
    dongle.inv[33540] = MODE_ECO
    await charger.set_amps(10)
    await charger.set_window(NOW, start=time(1))
    await charger.set_window(NOW, end=time(6))
    assert dongle.writes == []
    await charger.set_mode(MODE_CUSTOM, NOW)
    state = await charger.read()
    assert (state.mode, state.amps) == (MODE_CUSTOM, 10)
    assert state.window == (time(1), time(6))
    assert not state.enabled, "choosing a mode must not start a charge"
    assert charger.pending_amps is charger.pending_window is None


async def test_running_charge_survives_switch_to_customized(charger, dongle):
    dongle.inv[33540] = MODE_ECO
    dongle._charge(True)
    await charger.set_mode(MODE_CUSTOM, NOW)
    for _ in range(5):
        state = await charger.read()
    assert state.charging


async def test_switch_to_eco(charger, dongle):
    await charger.set_mode(MODE_ECO, NOW)
    assert dongle.writes == [(33540, 161)]


async def test_settings_apply_at_once_in_customized_mode(charger, dongle):
    await charger.set_amps(16)
    await charger.set_window(NOW, end=time(7))
    assert dongle.writes[0] == (33544, 160)
    assert (await charger.read()).window == (time(0, 30), time(7))
    with pytest.raises(ChargerError, match="current_out_of_range"):
        await charger.set_amps(33)


async def test_dropped_connections(charger, dongle):
    dongle.drop = 2
    assert (await charger.read()).amps == 24
    dongle.drop = 100
    with pytest.raises(ModbusError):
        await charger.read()
