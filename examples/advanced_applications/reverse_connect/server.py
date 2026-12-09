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

"""Initiate a reverse connection to client.py. Stop with Ctrl+C."""

# BEGIN MD
# ## Start the server and register the client
# `async with Server(...)` starts the server on port **4840** and stops it when
# the context exits. `addReverseConnect()` tells the server to initiate TCP to
# the client's listener on port **4843**. Its URL points at the client, while
# the client configuration still uses the server's endpoint URL.
#
# Registration returns a handle without waiting for a session. The server
# retries periodically if the client is unavailable, so start `client.py`
# first to avoid waiting for the next attempt.
# END MD

# BEGIN CODE
import asyncio

from o6 import Server


async def main():
    async with Server(port=4840) as server:
        handle = await server.addReverseConnect("opc.tcp://127.0.0.1:4843")
        # END CODE

        # BEGIN MD
        # ## Keep serving and clean up
        # Waiting on an unset `asyncio.Event` keeps the main task alive while
        # the event loop handles connections and reads. Ctrl+C cancels that
        # wait. The `finally` block removes the reverse-connect registration
        # before the server context shuts down.
        # END MD

        # BEGIN CODE
        try:
            print("Connecting to the client on port 4843. Press Ctrl+C to stop.", flush=True)
            await asyncio.Event().wait()
        finally:
            await server.removeReverseConnect(handle)
        # END CODE


# BEGIN MD
# ## Run the server
# `asyncio.run()` runs the main task and completes its cleanup on Ctrl+C.
# The server stays running after the example client reads and disconnects.
# END MD

# BEGIN CODE
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
# END CODE
