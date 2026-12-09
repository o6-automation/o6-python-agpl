# Minimal reverse connect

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
