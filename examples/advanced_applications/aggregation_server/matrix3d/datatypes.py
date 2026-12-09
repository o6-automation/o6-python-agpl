# Copyright (c) 2026 o6 Automation GmbH
#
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

"""Generated OPC UA matrix3d namespace declarations."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING
import uuid
import o6
import o6.ns.ns0 as ns0

if TYPE_CHECKING:
    from o6.node import ObjectNode as _ObjectNode
    from o6.node import VariableNode as _VariableNode
else:
    _ObjectNode = object
    _VariableNode = object


@o6.datatype(nodeId="ns=matrix3d;i=1001", browseName="MatrixRowType")
class MatrixRowType(ns0.datatypes.Structure):
    x: o6.Float
    y: o6.Float
    z: o6.Float


@o6.datatype(
    nodeId="ns=matrix3d;i=1002", browseName="Matrix3dType", defaultEncodingId="ns=matrix3d;i=1003"
)
class Matrix3dType(ns0.datatypes.Structure):
    rows: list[MatrixRowType]


del Any, TYPE_CHECKING, uuid, o6, ns0
