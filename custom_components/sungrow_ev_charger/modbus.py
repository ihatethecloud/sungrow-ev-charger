"""A small Modbus TCP client suited to a WiNet-S dongle.

The dongle drops connections and answers "busy" at random, so every request is
validated against its reply and retried. Requests are strictly serialised.
"""

from __future__ import annotations

import asyncio
import struct

RETRIES = 4
# Server failure, busy, gateway path/target errors: worth another try.
TRANSIENT_CODES = {4, 6, 10, 11}


class ModbusError(Exception):
    """The request did not succeed."""


class ModbusRefused(ModbusError):
    """The device answered with an exception code."""

    def __init__(self, code: int) -> None:
        super().__init__(f"device refused the request (Modbus exception {code})")
        self.code = code


class ModbusClient:
    """Serialised Modbus TCP requests over one reusable connection."""

    def __init__(
        self, host: str, port: int = 502, *, timeout: float = 4, pause: float = 0.3
    ) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout
        self._pause = pause
        self._lock = asyncio.Lock()
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._tid = 0

    async def read_input(self, unit: int, address: int, count: int) -> list[int]:
        return await self._read(unit, 4, address, count)

    async def read_holding(self, unit: int, address: int, count: int) -> list[int]:
        return await self._read(unit, 3, address, count)

    async def write(self, unit: int, address: int, values: list[int]) -> None:
        """Write one register (FC 6) or several in one request (FC 16)."""
        if len(values) == 1:
            pdu = struct.pack(">BHH", 6, address, values[0])
        else:
            n = len(values)
            pdu = struct.pack(f">BHHB{n}H", 16, address, n, n * 2, *values)
        reply = await self._request(unit, pdu)
        if reply[:5] != pdu[:5]:
            raise ModbusError("write was not acknowledged as sent")

    async def close(self) -> None:
        async with self._lock:
            self._drop()

    async def _read(self, unit: int, function: int, address: int, count: int):
        reply = await self._request(unit, struct.pack(">BHH", function, address, count))
        if len(reply) != 2 + count * 2 or reply[1] != count * 2:
            raise ModbusError("reply has the wrong length")
        return list(struct.unpack(f">{count}H", reply[2:]))

    async def _request(self, unit: int, pdu: bytes) -> bytes:
        async with self._lock:
            for attempt in range(1, RETRIES + 1):
                try:
                    async with asyncio.timeout(self._timeout):
                        reply = await self._exchange(unit, pdu)
                    await asyncio.sleep(self._pause)
                    return reply
                except ModbusRefused as err:
                    if err.code not in TRANSIENT_CODES or attempt == RETRIES:
                        raise
                except (OSError, EOFError, TimeoutError, ModbusError) as err:
                    self._drop()
                    if attempt == RETRIES:
                        reason = str(err) or type(err).__name__
                        raise ModbusError(
                            f"no valid answer from {self._host}: {reason}"
                        ) from err
                except BaseException:
                    # Cancelled mid-request: a late reply must not be read later.
                    self._drop()
                    raise
                await asyncio.sleep(self._pause * 2 * attempt)
        raise AssertionError("unreachable")

    async def _exchange(self, unit: int, pdu: bytes) -> bytes:
        if self._writer is None:
            self._reader, self._writer = await asyncio.open_connection(
                self._host, self._port
            )
        assert self._reader is not None
        self._tid = self._tid % 0xFFFF + 1
        self._writer.write(struct.pack(">HHHB", self._tid, 0, len(pdu) + 1, unit) + pdu)
        await self._writer.drain()
        tid, proto, length, r_unit = struct.unpack(
            ">HHHB", await self._reader.readexactly(7)
        )
        if proto != 0 or not 2 < length <= 260:
            raise ModbusError("malformed reply")
        body = await self._reader.readexactly(length - 1)
        if tid != self._tid or r_unit != unit or body[0] & 0x7F != pdu[0]:
            raise ModbusError("reply does not match the request")
        if body[0] & 0x80:
            raise ModbusRefused(body[1])
        return body

    def _drop(self) -> None:
        if self._writer is not None:
            self._writer.close()
        self._reader = self._writer = None
