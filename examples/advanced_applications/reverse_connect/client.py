#!/usr/bin/env python3
# Copyright 2026 (c) o6 Automation GmbH
# SPDX-License-Identifier: AGPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Listen for server.py, read the server time, and disconnect."""

# BEGIN MD
# ## Client setup
# The client listens for the server's TCP connection. Its endpoint URL still
# identifies the server on port **4840**; port **4843** is the separate client
# listener. Construct the client inside the async function so it uses the
# running event loop.
# END MD

# BEGIN CODE
import asyncio

from o6 import Client


async def main():
    # Keep the server's endpoint URL even though the client listens for TCP.
    client = Client("opc.tcp://localhost:4840")
    # END CODE

    # BEGIN MD
    # ## Listen and read
    # Start this script before `server.py`. `startReverseConnect()` binds to
    # loopback and waits for the server to connect and the OPC UA session to
    # activate. It replaces `connect()`; using `async with Client(...)` would
    # initiate an ordinary connection instead.
    #
    # Once connected, normal client operations work over the reverse connection.
    # Node `i=2258` is the standard `ServerStatus.CurrentTime` variable, so the
    # server needs no custom nodes. `finally` disconnects even if the read fails
    # or Ctrl+C cancels the task while waiting.
    # END MD

    # BEGIN CODE
    try:
        print("Waiting for the server on 127.0.0.1:4843 ...", flush=True)
        # Wait until the reverse connection and OPC UA session are ready.
        await client.startReverseConnect(port=4843, hostnames=["127.0.0.1"])
        print("Server time:", await client.read("i=2258"))  # ServerStatus.CurrentTime
    finally:
        await client.disconnect()
    # END CODE


# BEGIN MD
# ## Run the client
# `asyncio.run()` owns the event loop. The client exits after printing the
# server time; Ctrl+C also stops it while it waits for a connection.
# END MD

# BEGIN CODE
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
# END CODE
