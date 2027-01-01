"""A simulated WiNet-S with an inverter (unit 1) and a charger (unit 4)."""

import asyncio
import struct

import pytest
import pytest_socket

from custom_components.sungrow_ev_charger.charger import Charger
from custom_components.sungrow_ev_charger.modbus import ModbusClient

ON, OFF = 0xAA, 0x55


class FakeDongle:
    def __init__(self):
        self.inv = dict.fromkeys(range(33538, 33550), 0)
        self.inv.update({33538: 161, 33539: OFF, 33540: 163, 33544: 240})
        # 2027-01-02 00:30 to 23:26, the words read from the real inverter
        self.inv.update({33545: 17672, 33546: 27448, 33547: 34696, 33548: 27449})
        self.ev_in = dict.fromkeys(range(21299, 21322), 0)
        self.ev_in.update({21262: 320, 21309: 4816, 21311: 912, 21316: 6})
        self.ev_hold = {21210: 1}
        self.writes = []
        self.drop = 0
        self.car_accepts = True
        self.ends_session_after = None  # reads until the delayed "off"

    def _charge(self, on):
        self.inv[33539] = ON if on else OFF
        self.ev_in[21316] = 3 if on and self.car_accepts else (5 if on else 6)

    def _write(self, addr, values):
        self.writes.append((addr, *values))
        mode = self.inv[33540]
        if addr == 33539:
            self._charge(values[0] == ON)
        elif addr == 33540:
            if self.inv[33539] == ON:
                self.ends_session_after = 3
            elif values[0] == 163:
                self._charge(True)
            self.inv[addr] = values[0]
        elif addr == 33544 or (addr == 33545 and len(values) == 4):
            if mode != 163:
                return False
            self.inv.update(zip(range(addr, addr + len(values)), values, strict=True))
        else:
            return False
        return True

    def answer(self, unit, pdu):
        fc, addr, arg = struct.unpack(">BHH", pdu[:5])
        bank = {(1, 3): self.inv, (4, 4): self.ev_in, (4, 3): self.ev_hold}.get(
            (unit, fc)
        )
        if fc in (3, 4):
            if bank is None or any(a not in bank for a in range(addr, addr + arg)):
                return bytes([fc | 0x80, 2])
            if bank is self.inv and self.ends_session_after is not None:
                self.ends_session_after -= 1
                if self.ends_session_after < 0:
                    self.ends_session_after = None
                    self._charge(False)
            return struct.pack(
                f">BB{arg}H", fc, arg * 2, *(bank[a] for a in range(addr, addr + arg))
            )
        values = [arg] if fc == 6 else list(struct.unpack(f">{arg}H", pdu[6:]))
        assert unit == 1, "nothing may be written to the charger itself"
        return pdu[:5] if self._write(addr, values) else bytes([fc | 0x80, 4])

    async def serve(self, reader, writer):
        try:
            while True:
                tid, _, length, unit = struct.unpack(
                    ">HHHB", await reader.readexactly(7)
                )
                pdu = await reader.readexactly(length - 1)
                if self.drop:
                    self.drop -= 1
                    return
                reply = self.answer(unit, pdu)
                writer.write(struct.pack(">HHHB", tid, 0, len(reply) + 1, unit) + reply)
        except asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()


@pytest.fixture(autouse=True)
def _integrations(enable_custom_integrations):
    """Load custom integrations."""


@pytest.fixture
async def dongle(socket_enabled):
    pytest_socket.socket_allow_hosts(["127.0.0.1"])
    fake = FakeDongle()
    server = await asyncio.start_server(fake.serve, "127.0.0.1", 0)
    fake.port = server.sockets[0].getsockname()[1]
    yield fake
    server.close()


@pytest.fixture
async def charger(dongle):
    client = ModbusClient("127.0.0.1", dongle.port, timeout=1, pause=0)
    yield Charger(client, tick=0)
    await client.close()
