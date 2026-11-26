"""The adapter: one interface for every factory.

The robot side only ever calls get / set / status / snapshot with canonical
names. Which protocol or address sits behind them is decided by the config.
"""
import logging
from typing import Any

from .config import FactoryConfig, load_config
from .drivers import REGISTRY, Driver
from .errors import ConfigError, SafetyError, TagError
from .model import CANONICAL_TAGS, Status

log = logging.getLogger("adapter")


class Adapter:                                                                                 #The Adapter class is the main interface for the robot side to interact with different factory protocols. It provides methods to read and write canonical tags, manage the robot's status, and handle safety features like emergency stops.
    def __init__(self, config: FactoryConfig, driver: Driver):                                 #Adapter definition 
        self.config = config
        self.driver = driver

    @classmethod                                                                               #Build Adapter from yaml file 
    def from_config_file(cls, path) -> "Adapter":                                              #Definitipon of the build or build function
        config = load_config(path)                                                             #funtion to read and validate the configuration from a YAML file and return a FactoryConfig object
        driver_cls = REGISTRY.get(config.protocol)                                             #Check the comunication protocl fro the yaml file and get the driver class from the registry
        if driver_cls is None:                                                                 #Feddback if the protocol is unknown
            known = ", ".join(sorted(REGISTRY))
            raise ConfigError(f"Unknown protocol '{config.protocol}' (known: {known})")
        return cls(config, driver_cls(**config.connection))

    async def __aenter__(self) -> "Adapter":                                                   #Method to establish a connection waits for the feedback but allows other function to run while waiting for the connection to be established    
        await self.driver.connect()                                                            #Connects and await for connection to be established
        log.info("connected to %s (%s)", self.config.name, self.config.protocol)               #Prints the feedback of a successful connection to the log with the name of the factory and the protocol used
        return self

    async def __aexit__(self, *exc) -> None:                                                    #Method to close the connection and clean up resources when the adapter is no longer needed.
        await self.driver.close()

    # --- reading -------------------------------------------------------
    async def get(self, tag: str) -> Any:                                                       #Method to read a value from the robot
        spec = self._spec(tag)                                                                  #Look up into the tags of the canonical model
        raw = await self.driver.read(self.config.tags[tag])                                     #Returns the factory's current value for a TAG
        return spec.kind(raw)

    async def status(self) -> Status:                                                           #Check what is the status of the factory cell IDLE = 0 RUNNING = 1 FAULT = 2 ESTOPPED = 3
        raw = int(await self.get("status"))
        if self.config.status_map:
            if raw not in self.config.status_map:
                raise TagError(f"{self.config.name}: unmapped raw status {raw}")                #Feedback if any status feedback is not mapped to a canonical status
            return self.config.status_map[raw]
        return Status(raw)

    async def snapshot(self) -> dict[str, Any]:                                                 #Returns the factory's whole current state, with the status already translated, start, estop, status and cycle cout
        """Read every canonical tag. Handy for logs and diagnostics."""                         
        out: dict[str, Any] = {}
        for tag in CANONICAL_TAGS:
            out[tag] = await self.status() if tag == "status" else await self.get(tag)
        return out

    # --- writing -------------------------------------------------------
    async def set(self, tag: str, value: Any) -> None:                                          #Write Tags START and ESTOP are the only writable tags
        spec = self._spec(tag)
        if not spec.writable:
            raise TagError(f"Tag '{tag}' is read-only")                                         #Feedback if readable
        await self.driver.write(self.config.tags[tag], spec.kind(value))

    async def start(self) -> None:                                                              #Start order   
        """Start the robot cycle. Refused while the e-stop is active."""
        if await self.get("estop"):                                                             #Waiting until emergency stop is triggered
            raise SafetyError(f"{self.config.name}: start refused, e-stop is active")
        await self.set("start", True)                                                           

    async def stop(self) -> None:                                                               #Stop order
        await self.set("start", False)                                                          #Set Start to FALSE

    async def emergency_stop(self) -> None:
        """Always allowed, and always drops the start command too."""
        await self.set("estop", True)                                                           #Set estop to True            
        await self.set("start", False)                                                          #Set Start to False

    # --- helpers -------------------------------------------------------
    @staticmethod                                                                               #Method to look up the specification of a canonical tag, including its type and whether it is writable. Raises a TagError if the tag is unknown.
    def _spec(tag: str):
        try:
            return CANONICAL_TAGS[tag]
        except KeyError:
            raise TagError(f"Unknown canonical tag '{tag}'") from None
