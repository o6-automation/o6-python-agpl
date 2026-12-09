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


import asyncio

from o6 import Server


async def main():
    async with Server(port=4840) as server:
        handle = await server.addReverseConnect("opc.tcp://127.0.0.1:4843")


        try:
            print("Connecting to the client on port 4843. Press Ctrl+C to stop.", flush=True)
            await asyncio.Event().wait()
        finally:
            await server.removeReverseConnect(handle)



if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass