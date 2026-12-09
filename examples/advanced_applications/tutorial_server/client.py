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

"""
Client for the Distilling-System Server
=======================================

Talks to the `server.py` example: it connects, browses the
``DistillingSystem`` address space, reads the current batch state,
writes the writable ``SimulationSpeed`` / ``ManualControl`` variables
and an actuator, calls
the ``Shutdown`` method, and finally subscribes to the
``LastEventMessage`` variable to receive server-pushed event
notifications as the sim cycles.
"""

# BEGIN MD
# This example goes through the high-level ``o6.Client`` API end to
# end: connect, browse, read, write, call, subscribe.  Each
# interaction is wrapped in its own ``with Client(...)`` block -
# the call section uses a short-lived session, the subscription
# section uses its own session to keep the connection open while
# events stream in.
# END MD

import os

import socket
import time
from o6 import Client, Double, StatusCodeError

EXAMPLE_PORT = int(os.environ.get("O6_EXAMPLE_PORT", "4840"))
EXAMPLE_ENDPOINT = f"opc.tcp://localhost:{EXAMPLE_PORT}"

# BEGIN MD
# ## 1. Connection Setup
# `socket.gethostname()` builds the endpoint URL the same way the
# server does - keeping encrypted endpoints happy when the
# certificate was issued for the host's name.
# END MD

# BEGIN CODE
print("--- 1. Connection Setup ---")

localhost = "localhost"
endpoint_url = EXAMPLE_ENDPOINT
print(f"Connecting to {endpoint_url} ...")
# END CODE


# BEGIN MD
# ## 2. Browsing the Address Space
# `client.browse(nodeid, result_mask=63)` walks one level out from
# the given node and returns a list of `ReferenceDescription`
# objects.  The `result_mask=63` flag populates every field
# (browse name, display name, node class, type definition, ...);
# the default is `0`.
#
# We start from the standard ``Objects`` folder (`i=85`) and drill
# down to the `DistillingSystem` object so the script keeps
# working even if the server's namespace index changes.
# END MD

# BEGIN CODE
try:
    with Client(endpoint_url) as client:
        print("\n--- 2. Browsing the Address Space ---")
        print("Connected.")

        # Find the DistillingSystem object once, by name.
        for ref in client.browse("i=85", resultMask=63):
            if ref.browseName.name == "DistillingSystem":
                sys_id = ref.nodeId
                break
        else:
            raise RuntimeError("DistillingSystem not found in Objects folder")
        print(f"DistillingSystem = {sys_id}")

        # Walk one level deeper: Kettle, Status, Actuators, ...
        for ref in client.browse(sys_id, resultMask=63):
            print(f"  {ref.browseName.name:<18} ({ref.nodeId})")
# END CODE

except StatusCodeError as e:
    print(f"Error: connection failed: {e}")
    print(
        "Make sure the server is running: examples/advanced_applications/tutorial_server/server.py"
    )
except Exception as e:
    print(f"Error: {e}")


# BEGIN MD
# ## 3. Reading the Live State
# `client.read([...])` accepts a list of NodeIds and returns a
# matching list of values in a single ``Read`` service request.
# END MD

# BEGIN CODE
try:
    with Client(endpoint_url) as client:
        print("\n--- 3. Reading the Live State ---")

        # Grab every visible variable of the sim in one round-trip.
        values = client.read(
            [
                "ns=1;i=1201",  # Status/State
                "ns=1;i=1202",  # Status/Cycle
                "ns=1;i=1203",  # Status/Operating
                "ns=1;i=1204",  # Status/Setpoint
                "ns=1;i=1205",  # Status/ManualControl
                "ns=1;i=1206",  # Status/SimulationSpeed
                "ns=1;i=1301",  # Kettle/Level
                "ns=1;i=1302",  # Kettle/Temperature
                "ns=1;i=1401",  # Distillate/Level
                "ns=1;i=1501",  # Actuators/FillValve
                "ns=1;i=1502",  # Actuators/DrainValve
                "ns=1;i=1503",  # Actuators/Heater
                "ns=1;i=1601",  # Events/EventCount
                "ns=1;i=1603",  # Events/LastEventMessage
            ]
        )

        labels = [
            "State",
            "Cycle",
            "Operating",
            "Setpoint",
            "ManualControl",
            "SimulationSpeed",
            "Kettle/Level",
            "Kettle/Temperature",
            "Distillate/Level",
            "FillValve",
            "DrainValve",
            "Heater",
            "EventCount",
            "LastEvent",
        ]
        print("Current state:")
        for label, value in zip(labels, values):
            print(f"  {label:<22} = {value}")
# END CODE

except StatusCodeError as e:
    print(f"Error: read failed: {e}")
except Exception as e:
    print(f"Error: {e}")


# BEGIN MD
# ## 4. Writing the Writable Variables
# The sim is autonomous: it drives its own valves and heater.
# A client controls it through ``SimulationSpeed`` (a multiplier
# on simulation time, 0.1 to 100) and ``ManualControl``. While
# ``ManualControl`` is ``True`` the batch sequence pauses and the
# writable actuators ``FillValve``, ``DrainValve`` and ``Heater``
# drive the still.
#
# Wrapping the value in `Double(5.0)` is optional; the SDK
# infers the OPC UA data type from the Python type you pass in.
# We use the explicit form here to make the wire type obvious.
# END MD

# BEGIN CODE
try:
    with Client(endpoint_url) as client:
        print("\n--- 4. Writing the Writable Variables ---")

        # Run the sim five times faster.
        client.write("ns=1;i=1206", Double(5.0))
        time.sleep(0.2)
        new_speed = client.read("ns=1;i=1206")
        print(f"Wrote SimulationSpeed -> 5.0 (verified = {new_speed})")

        # Take over: pause the batch sequence and switch the heater on.
        client.write("ns=1;i=1205", True)
        time.sleep(0.2)
        client.write("ns=1;i=1503", True)
        time.sleep(0.2)
        heater = client.read("ns=1;i=1503")
        print(f"Wrote ManualControl -> True, Heater -> True (verified = {heater})")

        # Hand control back to the batch sequence at normal speed.
        client.write(["ns=1;i=1205", "ns=1;i=1206"], [False, Double(1.0)])
        time.sleep(0.2)
        manual = client.read("ns=1;i=1205")
        print(f"Wrote ManualControl -> False (verified = {manual})")
# END CODE

except StatusCodeError as e:
    print(f"Error: write failed: {e}")
except Exception as e:
    print(f"Error: {e}")


# BEGIN MD
# ## 5. Calling a Method
# `client.call(object_id, method_id, input_args)` invokes a
# server-side method.  The return value is a tuple
# ``(status_code, *output_args)``. The first element is the
# ``StatusCode``, the rest are the declared output arguments
# in order.
#
# The ``Start`` method on the distilling system is a no-op
# acknowledgement; ``Shutdown`` flips a flag the main loop checks
# on the next tick.  We call ``Start`` here (safe) and leave
# ``Shutdown`` out of the default flow so a run of this example
# doesn't kill the server while you're still poking at it.
# END MD

# BEGIN CODE
try:
    with Client(endpoint_url) as client:
        print("\n--- 5. Calling a Method ---")

        result = client.call(
            "ns=1;i=1000",  # DistillingSystem (object_id)
            "ns=1;i=2001",  # Start           (method_id)
            inputArgs=[],
        )
        status, *_ = result
        print(f"Start() -> {status.name}")
# END CODE

except StatusCodeError as e:
    print(f"Error: method call failed: {e}")
except Exception as e:
    print(f"Error: {e}")


# BEGIN MD
# ## 6. Subscribing to Events
# Polling `LastEventMessage` is wasteful. It almost never
# changes, but the client has no way to know that.  A
# `Subscription` plus a `MonitoredItem` lets the server *push*
# a notification only when the message actually changes.
#
# We open a second `with Client(...)` block because
# subscriptions are tied to the active session; the previous
# block's session was already torn down on exit.
# END MD

# BEGIN CODE
try:
    with Client(endpoint_url) as client:
        print("\n--- 6. Subscribing to Events ---")

        def on_data_change(monitored_item, value) -> None:
            """Server-pushed callback -- runs on the client's event loop."""
            print(f"  {monitored_item} changed -> {value}")

        print("Creating subscription (500 ms publishing interval)...")
        subscription = client.createSubscription(publishingInterval=500)

        print("Monitoring LastEventMessage (ns=1;i=1603)...")
        monitored_item = client.monitor(
            target="ns=1;i=1603",
            callback=on_data_change,
            subscription=subscription,
            samplingInterval=250,
        )

        # Give the sim time to fire a few state transitions.
        print("Listening for 5 seconds of sim events...")
        time.sleep(5.0)

        print("Cleaning up subscription...")
        monitored_item.delete()
        subscription.delete()
# END CODE

except StatusCodeError as e:
    print(f"Error: subscription failed: {e}")
except Exception as e:
    print(f"Error: {e}")

print("\n=== Example completed ===")
