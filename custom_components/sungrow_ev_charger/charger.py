"""Control of a Sungrow wallbox that a hybrid inverter manages.

The inverter overwrites the wallbox's own control registers, so every command
goes to the inverter. The wallbox is only read, to learn whether a car is
connected and what the charge is doing.

Addresses are protocol addresses. Meanings were cross-checked against an
SH6.0RS + AC007E-01 and the measurements published by
github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant (MIT).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from .modbus import ModbusClient

# Inverter, holding
INV_BLOCK = 33538
INV_COUNT = 11
REG_CHARGING = 33539
REG_MODE = 33540
REG_CURRENT = 33544
REG_WINDOW = 33545
# Wallbox
EV_RATED = 21262  # input, 0.1 A
EV_LIVE = 21309  # input: session energy (2 words), 21311 pilot ... 21316 status
EV_LIVE_COUNT = 8
EV_AVAILABLE = 21210  # holding

ON = 0xAA
OFF = 0x55
PORTS = (0xA1, 0xA2)

MODE_ECO = 161
MODE_CUSTOM = 163

MIN_AMPS = 6

STATUS = {
    1: "idle",
    2: "standby",
    3: "charging",
    4: "suspended_by_charger",
    5: "suspended_by_car",
    6: "completed",
    7: "reserved",
    8: "disabled",
    9: "fault",
}


class ChargerError(Exception):
    """A command could not be carried out. `key` names the translated message."""

    def __init__(self, key: str, **placeholders: str) -> None:
        super().__init__(key)
        self.key = key
        self.placeholders = placeholders


@dataclass(frozen=True)
class State:
    """One consistent reading of inverter and wallbox."""

    port: int
    charging_word: int
    mode: int
    amps: float
    window: tuple[time, time] | None
    status: str
    pilot_volts: float
    available: bool
    rated_amps: float
    session_wh: int

    @property
    def enabled(self) -> bool:
        return self.charging_word == ON

    @property
    def charging(self) -> bool:
        return self.status == "charging"

    @property
    def blockers(self) -> list[str]:
        """Why a charge cannot start now; empty when the charger is ready."""
        found = []
        if self.port not in PORTS:
            found.append("not_linked_to_inverter")
        if not self.available or self.status == "disabled":
            found.append("charger_disabled")
        if self.status == "fault":
            found.append("charger_fault")
        # Control pilot: about 12 V no car, 9 V connected, 6 V car wants power.
        if self.pilot_volts > 10.5:
            found.append("car_not_connected")
        elif self.pilot_volts < 2:
            found.append("no_pilot_signal")
        return found


def decode_window(words: list[int]) -> tuple[time, time] | None:
    """Decode start and end: local wall-clock times stored as if they were UTC."""
    start, end = words[0] | words[1] << 16, words[2] | words[3] << 16
    if not start or end <= start:
        return None
    return tuple(
        datetime.fromtimestamp(s, UTC).time().replace(second=0) for s in (start, end)
    )


def encode_window(start: time, end: time, now: datetime) -> list[int]:
    """Encode a daily window on today's date, or tomorrow's once it has ended.

    An end of 00:00 means midnight at the end of the day.
    """
    first = start.hour * 60 + start.minute
    last = end.hour * 60 + end.minute or 24 * 60
    if first >= last:
        raise ChargerError("end_before_start")
    day = datetime(now.year, now.month, now.day, tzinfo=UTC)
    if now.hour * 60 + now.minute >= last:
        day += timedelta(days=1)
    words: list[int] = []
    for minutes in (first, last):
        seconds = int((day + timedelta(minutes=minutes)).timestamp())
        words += [seconds & 0xFFFF, seconds >> 16]
    return words


class Charger:
    """Reads the charger and carries out commands, confirming each one."""

    def __init__(
        self,
        client: ModbusClient,
        inverter_unit: int = 1,
        charger_unit: int = 4,
        *,
        tick: float = 1,
    ) -> None:
        self._client = client
        self._inv = inverter_unit
        self._ev = charger_unit
        self._tick = tick
        self._command = asyncio.Lock()
        # Chosen outside customized mode, where the inverter refuses them.
        self.pending_amps: float | None = None
        self.pending_window: tuple[time, time] | None = None

    async def read(self) -> State:
        # One block: read singly, the dongle returns 0 for some of these words.
        inv = await self._client.read_holding(self._inv, INV_BLOCK, INV_COUNT)
        live = await self._client.read_input(self._ev, EV_LIVE, EV_LIVE_COUNT)
        rated = await self._client.read_input(self._ev, EV_RATED, 1)
        available = await self._client.read_holding(self._ev, EV_AVAILABLE, 1)
        at = REG_WINDOW - INV_BLOCK
        return State(
            port=inv[0],
            charging_word=inv[REG_CHARGING - INV_BLOCK],
            mode=inv[REG_MODE - INV_BLOCK],
            amps=inv[REG_CURRENT - INV_BLOCK] / 10,
            window=decode_window(inv[at : at + 4]),
            status=STATUS.get(live[7], "reserved"),
            pilot_volts=live[2] / 100,
            available=available[0] == 1,
            rated_amps=rated[0] / 10,
            session_wh=live[0] | live[1] << 16,
        )

    async def start(self) -> None:
        """Start a charge once the charger is ready, and see that it began."""
        async with self._command:
            state = await self.read()
            if state.blockers:
                raise ChargerError("not_ready", reasons=", ".join(state.blockers))
            if state.enabled and state.charging:
                return
            await self._write(REG_CHARGING, ON)
            await self._confirm(lambda s: s.enabled)
        # Outside the lock, so that Stop works while waiting for the car.
        for _ in range(9):
            await asyncio.sleep(self._tick * 5)
            state = await self.read()
            if state.charging or not state.enabled:
                break
        if state.charging or state.mode == MODE_ECO:
            # In ECO mode the inverter may rightly wait for surplus.
            return
        raise ChargerError("did_not_start", status=state.status)

    async def stop(self) -> None:
        async with self._command:
            await self._write(REG_CHARGING, OFF)
            await self._confirm(lambda s: not s.enabled)

    async def set_mode(self, mode: int, now: datetime) -> None:
        """Change mode without starting a charge or losing a running one."""
        async with self._command:
            state = await self.read()
            if state.port not in PORTS:
                raise ChargerError("not_ready", reasons="not_linked_to_inverter")
            if state.mode != mode:
                was_on = state.enabled
                await self._write(REG_MODE, mode)
                if mode == MODE_CUSTOM and not was_on:
                    # Entering customized mode switches charging on by itself.
                    await self._write(REG_CHARGING, OFF)
                await self._confirm(lambda s: s.mode == mode)
                if mode == MODE_CUSTOM:
                    try:
                        await self._apply_pending(now)
                    finally:
                        await self._restore_charging(was_on)
            elif mode == MODE_CUSTOM:
                await self._apply_pending(now)

    async def set_amps(self, amps: float) -> None:
        async with self._command:
            state = await self.read()
            if not MIN_AMPS <= amps <= state.rated_amps:
                raise ChargerError("current_out_of_range", max=f"{state.rated_amps:g}")
            if state.mode != MODE_CUSTOM:
                self.pending_amps = amps
                return
            await self._write_amps(amps)

    async def set_window(
        self, now: datetime, *, start: time | None = None, end: time | None = None
    ) -> None:
        async with self._command:
            state = await self.read()
            old = self.pending_window or state.window or (time(0), time(0))
            window = (
                old[0] if start is None else start,
                old[1] if end is None else end,
            )
            encode_window(*window, now)  # raises when it is not a valid window
            if state.mode != MODE_CUSTOM:
                self.pending_window = window
                return
            await self._write_window(window, now)

    async def _apply_pending(self, now: datetime) -> None:
        if self.pending_amps is not None:
            await self._write_amps(self.pending_amps)
        if self.pending_window is not None:
            await self._write_window(self.pending_window, now)

    async def _write_amps(self, amps: float) -> None:
        await self._write(REG_CURRENT, round(amps * 10))
        await self._confirm(lambda s: abs(s.amps - amps) < 0.05)
        self.pending_amps = None

    async def _write_window(self, window: tuple[time, time], now: datetime) -> None:
        await self._write(REG_WINDOW, *encode_window(*window, now))
        # Only the times: the inverter moves the date on by itself.
        await self._confirm(lambda s: s.window == window)
        self.pending_window = None

    async def _restore_charging(self, was_on: bool) -> None:
        if was_on:
            # The mode change ends the session after a delay of up to 16 s; an
            # "on" written before that would be overwritten.
            for _ in range(10):
                if not (await self.read()).enabled:
                    break
                await asyncio.sleep(self._tick * 2)
            await self._write(REG_CHARGING, ON)
            await self._confirm(lambda s: s.enabled)
        elif (await self.read()).enabled:
            await self._write(REG_CHARGING, OFF)
            await self._confirm(lambda s: not s.enabled)

    async def _write(self, address: int, *values: int) -> None:
        await self._client.write(self._inv, address, list(values))

    async def _confirm(self, done) -> State:
        for _ in range(5):
            await asyncio.sleep(self._tick)
            state = await self.read()
            if done(state):
                return state
        raise ChargerError("not_confirmed")
