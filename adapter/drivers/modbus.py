"""Modbus TCP driver. Address format: holding register number (int)."""
from typing import Any

from .base import Driver


class ModbusDriver(Driver):
    def __init__(self, host: str, port: int = 502, unit: int = 1, **_ignored):              #Yaml request param
        self.host, self.port, self.unit = host, port, unit
        self._client = None

    async def connect(self) -> None:
        from pymodbus.client import AsyncModbusTcpClient                                    #Lazy import, see opcua.py

        self._client = AsyncModbusTcpClient(self.host, port=self.port)                      #Creates the client with the host and port
        if not await self._client.connect():                                                #Wait for the connection to be established
            raise ConnectionError(f"Modbus connect failed: {self.host}:{self.port}")        #Feedback if the connection fails

    async def close(self) -> None:                                                          #Shutdown link
        if self._client is not None:
            self._client.close()
            self._client = None

    async def read(self, address: int) -> Any:                                              #Read a single holding register from the Modbus server at the specified address. Returns the value of the register.
        rr = await self._client.read_holding_registers(address, count=1, slave=self.unit)   #Read the holding register at the specified address
        if rr.isError():                                                                    #Feedback if the read operation fails
            raise ConnectionError(f"Modbus read error at register {address}: {rr}")
        return rr.registers[0]

    async def write(self, address: int, value: Any) -> None:                                #Write a single holding register to the Modbus server at the specified address with the given value. The value is converted to an integer before writing.
        rr = await self._client.write_register(address, int(value), slave=self.unit)        #Write the value to the holding register at the specified address
        if rr.isError():                                                                    #Feedback if the write operation fails    
            raise ConnectionError(f"Modbus write error at register {address}: {rr}")
