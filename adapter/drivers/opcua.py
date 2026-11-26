"""OPC UA driver. Address format: browse path under Objects, e.g. "Station/Start"."""
from typing import Any

from .base import Driver


class OpcUaDriver(Driver):
    def __init__(self, url: str, namespace: str, **_ignored):                       #Yaml request param
        self.url = url
        self.namespace = namespace
        self._client = None
        self._idx = None
        self._nodes: dict[str, Any] = {}

    async def connect(self) -> None:
        from asyncua import Client                                                   #Imported here so tests don't need asyncua

        self._client = Client(self.url)                                              #Creates OPC Client
        await self._client.connect()                                                 #Starts connection and waits for it to be established    
        self._idx = await self._client.get_namespace_index(self.namespace)           #After the connection is established, retrieves the namespace index. This index is used to construct fully qualified node identifiers for OPC UA nodes within that namespace.

    async def close(self) -> None:                                                   #Shutdown link 
        if self._client is not None:
            await self._client.disconnect()                                          #Wait for disconnection
            self._client = None                                                      #Set the client to None to indicate that the connection is closed    
            self._nodes.clear()                                                      #Clear node cache as each is independent for each connection

    async def _node(self, address: str):                                             # Find the server node for a text address like "Station/Start", and remember it.                  
        if address not in self._nodes:                                               # First time we see this address: not in the notebook yet, so look it up.
            path = [f"{self._idx}:{part}" for part in address.split("/")]            # Cut "Station/Start" at the slash and put the namespace number in front of  # each part: ["2:Station", "2:Start"]. That's the form the server expects.  
            self._nodes[address] = await self._client.nodes.objects.get_child(path)  # Ask the server, over the network, for the item at that path, starting from # its Objects folder. Wait for the answer, then save the handle in the notebook.
        return self._nodes[address]

    async def read(self, address: str) -> Any:
        return await (await self._node(address)).read_value()                        #Double await: first get the node, then read its value. Both are async operations.

    async def write(self, address: str, value: Any) -> None:
        await (await self._node(address)).write_value(value)                         #Double await: first get the node, then write its value. Both are async operations.   
