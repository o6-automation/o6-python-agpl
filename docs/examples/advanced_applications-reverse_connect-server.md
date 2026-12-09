# Minimal Reverse Connect

## Minimal reverse connect

The **server initiates TCP** to the listening client. After that, the client
opens its OPC UA session and reads normally over the same connection.
Both scripts use the async API with `asyncio.run()`.

From the repository root, with `o6` installed in your Python environment,
start the client in one terminal:

```sh
python examples/advanced_applications/reverse_connect/client.py
```

Then start the server in another terminal:

```sh
python examples/advanced_applications/reverse_connect/server.py
```

The client prints `Server time: ...` and exits. Stop the server with Ctrl+C.
In this checkout you can use `.venv/bin/python` in place of `python`.

Port **4840** is the server endpoint; port **4843** is the client's reverse
connection listener. `Client(...)` still needs the server endpoint URL.
`startReverseConnect()` replaces `connect()` and waits until the session is
ready. Avoid `with Client(...)` here because it calls ordinary `connect()`.

The server retries periodically if the client is unavailable (the stack's
default interval is 15 seconds), so starting the server first also works.
`removeReverseConnect(handle)` unregisters those attempts during shutdown.

This local example uses anonymous access without encryption. For separate
machines, bind the client to a reachable interface, point the server's
`addReverseConnect()` URL at that client, and set the client's endpoint URL
to the server's advertised endpoint. The network must permit server-to-client
TCP traffic on the client's listening port.


## client.py

Listen for server.py, read the server time, and disconnect.

### Client setup
The client listens for the server's TCP connection. Its endpoint URL still
identifies the server on port **4840**; port **4843** is the separate client
listener. Construct the client inside the async function so it uses the
running event loop.

```python
import asyncio

from o6 import Client


async def main():
    # Keep the server's endpoint URL even though the client listens for TCP.
    client = Client("opc.tcp://localhost:4840")
```

### Listen and read
Start this script before `server.py`. `startReverseConnect()` binds to
loopback and waits for the server to connect and the OPC UA session to
activate. It replaces `connect()`; using `async with Client(...)` would
initiate an ordinary connection instead.

Once connected, normal client operations work over the reverse connection.
Node `i=2258` is the standard `ServerStatus.CurrentTime` variable, so the
server needs no custom nodes. `finally` disconnects even if the read fails
or Ctrl+C cancels the task while waiting.

```python
try:
    print("Waiting for the server on 127.0.0.1:4843 ...", flush=True)
    # Wait until the reverse connection and OPC UA session are ready.
    await client.startReverseConnect(port=4843, hostnames=["127.0.0.1"])
    print("Server time:", await client.read("i=2258"))  # ServerStatus.CurrentTime
finally:
    await client.disconnect()
```

### Run the client
`asyncio.run()` owns the event loop. The client exits after printing the
server time; Ctrl+C also stops it while it waits for a connection.

```python
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
```

## server.py

Initiate a reverse connection to client.py. Stop with Ctrl+C.

### Start the server and register the client
`async with Server(...)` starts the server on port **4840** and stops it when
the context exits. `addReverseConnect()` tells the server to initiate TCP to
the client's listener on port **4843**. Its URL points at the client, while
the client configuration still uses the server's endpoint URL.

Registration returns a handle without waiting for a session. The server
retries periodically if the client is unavailable, so start `client.py`
first to avoid waiting for the next attempt.

```python
import asyncio

from o6 import Server


async def main():
    async with Server(port=4840) as server:
        handle = await server.addReverseConnect("opc.tcp://127.0.0.1:4843")
```

### Keep serving and clean up
Waiting on an unset `asyncio.Event` keeps the main task alive while
the event loop handles connections and reads. Ctrl+C cancels that
wait. The `finally` block removes the reverse-connect registration
before the server context shuts down.

```python
try:
    print("Connecting to the client on port 4843. Press Ctrl+C to stop.", flush=True)
    await asyncio.Event().wait()
finally:
    await server.removeReverseConnect(handle)
```

### Run the server
`asyncio.run()` runs the main task and completes its cleanup on Ctrl+C.
The server stays running after the example client reads and disconnects.

```python
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
```

## Source Code

Download these files into the same folder to run the example:

- <a href="/o6-python/examples/advanced_applications-reverse_connect-server/README.md" download="README.md"><code>README.md</code></a>
- [`client.py`](advanced_applications-reverse_connect-server/client.py)
- [`server.py`](advanced_applications-reverse_connect-server/server.py)
