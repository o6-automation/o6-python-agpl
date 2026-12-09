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

"""Publication of namespace declaration graphs into one server."""

from __future__ import annotations

from contextlib import contextmanager
import enum
from functools import partial
import heapq
import logging
from types import ModuleType
from typing import Any, Callable

import o6
from o6 import _server_construction
from o6._browse import _browse_description
from o6._declarations import (
    DataTypeSpec,
    EnumTypeSpec,
    InstanceDeclaration,
    MethodSpec,
    ObjectTypeSpec,
    ReferenceTypeSpec,
    TypeDeclaration,
    VariableTypeSpec,
    _instance_declaration,
    _namespace_index,
    _resolved_modelling_rule,
    _declaration_nodeid,
    _declared_text,
    _type_declaration,
    _type_target_nodeid,
)
from o6._server_construction import (
    _apply_access_restrictions,
    _apply_role_permissions,
    _construct_declaration,
)
from o6.node import VariableNode
from o6.ns import ns0

_logger = logging.getLogger(__name__)

_ORGANIZES = "i=35"
_OBJECTS_FOLDER = "i=85"
_HAS_ENCODING = "i=38"
_HAS_PROPERTY = "i=46"
_PROPERTY_TYPE = "i=68"
_DATA_TYPE_ENCODING_TYPE = "i=76"
_DEFAULT_BINARY = "Default Binary"
_ENUM_PROPERTIES = ("EnumStrings", "EnumValues", "OptionSetValues")


def _is_referencetype_base(base: type) -> bool:
    declaration = vars(base).get("__o6_declaration__")
    return isinstance(declaration, TypeDeclaration) and isinstance(
        declaration.attributes, ReferenceTypeSpec
    )


def _is_variabletype_base(base: type) -> bool:
    declaration = vars(base).get("__o6_declaration__")
    return isinstance(declaration, TypeDeclaration) and isinstance(
        declaration.attributes, VariableTypeSpec
    )


def _is_objecttype_base(base: type) -> bool:
    declaration = vars(base).get("__o6_declaration__")
    return isinstance(declaration, TypeDeclaration) and isinstance(
        declaration.attributes, ObjectTypeSpec
    )


@contextmanager
def _temporarily_concrete(server: Any, type_ids: set[o6.NodeId]):
    for type_id in type_ids:
        server._run_on_loop(
            partial(server._set_type_abstract, type_id, False), sync_result=True, wait=True
        )
    try:
        yield
    finally:
        for type_id in type_ids:
            server._run_on_loop(
                partial(server._set_type_abstract, type_id, True), sync_result=True, wait=True
            )


def _namespace_values(ns: ModuleType) -> list[Any]:
    """Return declarations from a namespace package and its category modules."""
    modules = [ns]
    modules.extend(
        category
        for name in ("reftypes", "datatypes", "vartypes", "objtypes", "instances")
        if isinstance((category := getattr(ns, name, None)), ModuleType)
    )
    values: list[Any] = []
    seen: set[int] = set()
    for module in modules:
        for name, value in vars(module).items():
            if name.startswith("_") or id(value) in seen:
                continue
            seen.add(id(value))
            values.append(value)
    return values


class _NamespaceInventory:
    """One scan of the declarations exported by a namespace package."""

    __slots__ = ("module", "values", "markers", "instances")

    def __init__(self, ns: ModuleType) -> None:
        self.module = ns
        self.values = _namespace_values(ns)
        self.markers: dict[Any, list[type]] = {}
        for value in self.values:
            if not isinstance(value, type):
                continue
            declaration = vars(value).get("__o6_declaration__")
            if isinstance(declaration, TypeDeclaration):
                self.markers.setdefault(declaration.nodeclass, []).append(value)
        self.instances = list(ns.__dict__.get("__O6_INSTANCES__", ()))

    def for_nodeclass(self, nodeclass: Any) -> list[type]:
        return self.markers.get(nodeclass, [])


def _collect_variabletype_markers(ns: ModuleType) -> list[type]:
    return _NamespaceInventory(ns).for_nodeclass(ns0.datatypes.NodeClass.VARIABLE_TYPE)


class _NamespacePublisher:
    """Cold-path publication of one namespace declaration graph."""

    def __init__(
        self,
        server: Any,
        registered_modules: list[ModuleType],
        inventory: _NamespaceInventory,
    ) -> None:
        self._server = server
        self._nodeset_modules = registered_modules
        self._inventory = inventory
        self._created_types: set[type] = set()
        self._created_children: set[tuple[type, int]] = set()
        self._materialized: dict[int, o6.NodeId] = {}
        self._completed_roots: set[int] = set()
        self._publishing = False

    def publish(self) -> None:
        if self._publishing:
            raise RuntimeError(
                f"Namespace {self._inventory.module.__name__} is already being published"
            )
        self._publishing = True
        try:
            self._inventory = _NamespaceInventory(self._inventory.module)
            self._inject_referencetype_markers()
            self._inject_datatype_markers()
            self._inject_datatype_children()
            self._inject_variabletype_markers()
            self._inject_objecttype_markers()
            self._inject_type_interfaces()
            self._inject_instances()
            self._inject_type_references()
            _materialize_instance_references(
                self._server,
                [
                    child
                    for marker in self._inventory.values
                    if isinstance(marker, type)
                    and isinstance(
                        declaration := vars(marker).get("__o6_declaration__"), TypeDeclaration
                    )
                    for child in declaration.instances
                ],
            )
            self._inject_datatype_metadata()
        finally:
            self._publishing = False

    def _create_type(self, marker: type, create: Callable[[], Any]) -> None:
        if marker not in self._created_types:
            self._server._run_on_loop(create, sync_result=True, wait=True)
            self._created_types.add(marker)

    def _inject_datatype_children(self) -> None:
        for value in self._inventory.values:
            if not isinstance(value, type):
                continue
            declaration = vars(value).get("__o6_declaration__")
            if (
                isinstance(declaration, TypeDeclaration)
                and isinstance(declaration.attributes, (DataTypeSpec, EnumTypeSpec))
                and declaration.instances
            ):
                self._inject_type_children(value)

    def _inject_datatype_markers(self) -> None:
        if self._inventory.module is ns0:
            return
        markers = self._inventory.for_nodeclass(ns0.datatypes.NodeClass.DATA_TYPE)
        for marker in markers:
            declaration = _type_declaration(marker)
            spec = declaration.attributes
            assert isinstance(spec, (DataTypeSpec, EnumTypeSpec))
            parent = spec.parent or o6.NodeId(ns0.datatypes.BaseDataType)
            node_attrs = ns0.datatypes.DataTypeAttributes()
            node_attrs.displayName = _declared_text(declaration.displayname)
            if declaration.description is not None:
                node_attrs.description = _declared_text(declaration.description)
            node_attrs.isAbstract = bool(spec.is_abstract)
            try:
                self._create_type(
                    marker,
                    partial(
                        self._server._add_data_type_node,
                        declaration.nodeid,
                        parent,
                        o6.NodeId(ns0.reftypes.HasSubtype),
                        o6.QualifiedName(declaration.browsename),
                        node_attrs,
                    ),
                )
            except o6.StatusCodeError as exc:
                _logger.debug("Skipping data type %s: %s", marker.__name__, exc)
            _apply_role_permissions(self._server, declaration.nodeid, declaration.role_permissions)
            _apply_access_restrictions(
                self._server, declaration.nodeid, declaration.access_restrictions
            )

    def _inject_datatype_metadata(self) -> None:
        """Add the encoding and enumeration nodes a DataType requires.

        OPC UA Part 3, 5.8.3: a concrete structure has a "Default Binary"
        DataTypeEncoding, and an enumeration an EnumStrings or EnumValues
        Property. Declared nodes and references must be published first so
        authored Properties are reused. Compiled structures still need the
        HasEncoding reference to "Default Binary"; decorated DataTypes can
        also need the encoding Object or enumeration Property itself.
        Repeated publication adds nothing.
        """
        if self._inventory.module is ns0:
            return
        for marker in self._inventory.for_nodeclass(ns0.datatypes.NodeClass.DATA_TYPE):
            declaration = _type_declaration(marker)
            spec = declaration.attributes
            try:
                if isinstance(spec, DataTypeSpec) and spec.default_encoding_id is not None:
                    self._inject_default_encoding(declaration.nodeid, spec.default_encoding_id)
                elif isinstance(spec, EnumTypeSpec) and spec.enum_description is not None:
                    self._inject_enum_property(marker, declaration.nodeid, spec.enum_description)
            except o6.StatusCodeError as exc:
                _logger.debug("Skipping DataType metadata of %s: %s", marker.__name__, exc)

    def _existing_node(self, nodeid: o6.NodeId) -> tuple[Any, o6.QualifiedName] | None:
        try:
            node_class = self._server._run_on_loop(
                partial(self._server._read_attribute, nodeid, int(o6.AttributeId.NODE_CLASS)),
                sync_result=True,
                wait=True,
            )
            browse_name = self._server._run_on_loop(
                partial(self._server._read_attribute, nodeid, int(o6.AttributeId.BROWSE_NAME)),
                sync_result=True,
                wait=True,
            )
        except o6.StatusCodeError as exc:
            if exc.code == o6.StatusCode.BAD_NODE_ID_UNKNOWN:
                return None
            raise
        return node_class, browse_name

    def _inject_default_encoding(self, datatype: o6.NodeId, encoding: o6.NodeId) -> None:
        name = o6.QualifiedName(0, _DEFAULT_BINARY)
        existing = self._existing_node(encoding)
        if existing is None:
            attributes = ns0.datatypes.ObjectAttributes()
            attributes.displayName = o6.LocalizedText(_DEFAULT_BINARY)
            # A DataTypeEncoding has no hierarchical parent.
            self._server._run_on_loop(
                partial(
                    self._server._add_object_node,
                    encoding,
                    o6.NodeId(),
                    o6.NodeId(),
                    name,
                    o6.NodeId(_DATA_TYPE_ENCODING_TYPE),
                    attributes,
                ),
                sync_result=True,
                wait=True,
            )
        elif existing != (ns0.datatypes.NodeClass.OBJECT, name):
            _logger.warning(
                "Not adding the Default Binary encoding of DataType %s: its NodeId %s "
                "belongs to another node",
                datatype,
                encoding,
            )
            return
        self._server._add_reference_once(datatype, encoding, o6.NodeId(_HAS_ENCODING))

    def _inject_enum_property(self, marker: type, datatype: o6.NodeId, description: Any) -> None:
        query = _browse_description(
            datatype,
            ns0.datatypes.BrowseDirection.FORWARD,
            _HAS_PROPERTY,
            False,
            0,
            ns0.datatypes.BrowseResultMask.BROWSE_NAME,
        )
        properties = self._server._run_on_loop(
            partial(self._server._browse_references, datatype, query), sync_result=True, wait=True
        )
        declared = [o6.QualifiedName(0, name) for name in _ENUM_PROPERTIES]
        if any(ref.browseName == name for ref in properties for name in declared):
            return
        fields = list(description.enumDefinition.fields)
        values = [int(field.value) for field in fields]
        labels = [
            field.displayName if str(field.displayName.text) else o6.LocalizedText(str(field.name))
            for field in fields
        ]
        value: Any
        if issubclass(marker, enum.Flag):
            # One label per bit position; unused bits have an empty label.
            if any(bit <= 0 or bit & (bit - 1) for bit in values):
                return
            name, data_type = "OptionSetValues", o6.NodeId(o6.LocalizedText)
            by_bit = {bit.bit_length() - 1: label for bit, label in zip(values, labels)}
            value = [by_bit.get(bit, o6.LocalizedText("")) for bit in range(max(by_bit) + 1)]
        elif values == list(range(len(values))):
            name, data_type, value = "EnumStrings", o6.NodeId(o6.LocalizedText), labels
        else:
            name, data_type = "EnumValues", o6.NodeId(ns0.datatypes.EnumValueType)
            value = [
                ns0.datatypes.EnumValueType(
                    value=o6.Int64(number), displayName=label, description=field.description
                )
                for number, label, field in zip(values, labels, fields)
            ]
        nodeid = _property_nodeid(datatype, name)
        if self._existing_node(nodeid) is not None:
            _logger.warning(
                "Not adding the %s Property of DataType %s: its NodeId %s belongs to "
                "another node",
                name,
                datatype,
                nodeid,
            )
            return
        attributes = ns0.datatypes.VariableAttributes()
        attributes.displayName = o6.LocalizedText(name)
        attributes.dataType = data_type
        attributes.valueRank = 1
        attributes.arrayDimensions = [o6.UInt32(len(value))]
        attributes.accessLevel = int(ns0.datatypes.AccessLevelType.CURRENT_READ)
        attributes.userAccessLevel = attributes.accessLevel
        attributes.value = value
        self._server._run_on_loop(
            partial(
                self._server._add_variable_node,
                nodeid,
                datatype,
                o6.NodeId(_HAS_PROPERTY),
                o6.QualifiedName(0, name),
                o6.NodeId(_PROPERTY_TYPE),
                attributes,
            ),
            sync_result=True,
            wait=True,
        )

    def _inject_instances(self) -> None:
        if self._inventory.instances:
            _materialize_instances(
                self._server, self._inventory.instances, self._materialized, self._completed_roots
            )

    def _inject_referencetype_markers(self) -> None:
        markers = self._inventory.for_nodeclass(ns0.datatypes.NodeClass.REFERENCE_TYPE)
        if not markers:
            return
        nid_to_marker = {str(_type_declaration(marker).nodeid): marker for marker in markers}
        for marker_list in self._registered_reference_types().values():
            for marker in marker_list:
                nid_to_marker.setdefault(str(_type_declaration(marker).nodeid), marker)
        references_root = o6.NodeId("i=31")
        for marker in self._toposort_markers(markers, nid_to_marker):
            parent_nid = self._parent_nodeid_of(marker, references_root)
            declaration = _type_declaration(marker)
            spec = declaration.attributes
            assert isinstance(spec, ReferenceTypeSpec)
            node_attrs = ns0.datatypes.ReferenceTypeAttributes()
            node_attrs.displayName = _declared_text(declaration.displayname)
            if declaration.description is not None:
                node_attrs.description = _declared_text(declaration.description)
            node_attrs.isAbstract = bool(spec.is_abstract)
            node_attrs.symmetric = bool(spec.is_symmetric)
            if spec.inverse_name is not None:
                node_attrs.inverseName = spec.inverse_name
            try:
                self._create_type(
                    marker,
                    partial(
                        self._server._add_reference_type_node,
                        declaration.nodeid,
                        parent_nid,
                        o6.NodeId(ns0.reftypes.HasSubtype),
                        o6.QualifiedName(declaration.browsename),
                        node_attrs,
                    ),
                )
            except o6.StatusCodeError as exc:
                _logger.debug("Skipping reference type %s: %s", marker.__name__, exc)
            _apply_role_permissions(self._server, declaration.nodeid, declaration.role_permissions)
            _apply_access_restrictions(
                self._server, declaration.nodeid, declaration.access_restrictions
            )

    def _inject_variabletype_markers(self) -> None:
        markers = self._ordered_markers(
            ns0.datatypes.NodeClass.VARIABLE_TYPE, _is_variabletype_base
        )
        if not markers:
            return
        created: list[type] = []
        for marker in markers:
            declaration = _type_declaration(marker)
            spec = declaration.attributes
            assert isinstance(spec, VariableTypeSpec)
            parent = self._parent_nodeid_of(
                marker, o6.NodeId(ns0.vartypes.BaseVariableType), _is_variabletype_base
            )
            node_attrs = ns0.datatypes.VariableTypeAttributes()
            node_attrs.displayName = _declared_text(declaration.displayname)
            if declaration.description is not None:
                node_attrs.description = _declared_text(declaration.description)
            node_attrs.dataType = spec.data_type
            node_attrs.valueRank = spec.value_rank
            node_attrs.isAbstract = bool(spec.is_abstract)
            if spec.array_dimensions:
                node_attrs.arrayDimensions = [o6.UInt32(value) for value in spec.array_dimensions]
            elif spec.value_rank >= 1:
                node_attrs.arrayDimensions = [o6.UInt32(0)] * spec.value_rank
            if spec.value is not None:
                from o6.util import _coerce_builtin_value

                node_attrs.value = _coerce_builtin_value(spec.data_type, spec.value)
            try:
                self._create_type(
                    marker,
                    partial(
                        self._server._add_variable_type_node,
                        declaration.nodeid,
                        parent,
                        o6.NodeId(ns0.reftypes.HasSubtype),
                        o6.QualifiedName(declaration.browsename),
                        o6.NodeId(),
                        node_attrs,
                    ),
                )
            except o6.StatusCodeError as exc:
                exc.add_note(
                    f"while materializing VariableType {marker.__name__!r} "
                    f"({declaration.nodeid})"
                )
                raise
            self._server._attach_instance_type(marker, VariableNode)
            _apply_role_permissions(self._server, declaration.nodeid, declaration.role_permissions)
            _apply_access_restrictions(
                self._server, declaration.nodeid, declaration.access_restrictions
            )
            created.append(marker)
        for marker in created:
            self._inject_type_children(marker)

    def _inject_objecttype_markers(self) -> None:
        markers = self._ordered_markers(ns0.datatypes.NodeClass.OBJECT_TYPE, _is_objecttype_base)
        if not markers:
            return
        created: list[type] = []
        for marker in markers:
            declaration = _type_declaration(marker)
            spec = declaration.attributes
            assert isinstance(spec, ObjectTypeSpec)
            parent = self._parent_nodeid_of(
                marker, o6.NodeId(ns0.objtypes.BaseObjectType), _is_objecttype_base
            )
            node_attrs = ns0.datatypes.ObjectTypeAttributes()
            node_attrs.displayName = _declared_text(declaration.displayname)
            if declaration.description is not None:
                node_attrs.description = _declared_text(declaration.description)
            node_attrs.isAbstract = bool(spec.is_abstract)
            try:
                self._create_type(
                    marker,
                    partial(
                        self._server._add_object_type_node,
                        declaration.nodeid,
                        parent,
                        o6.NodeId(ns0.reftypes.HasSubtype),
                        o6.QualifiedName(declaration.browsename),
                        node_attrs,
                    ),
                )
            except o6.StatusCodeError as exc:
                exc.add_note(
                    f"while materializing ObjectType {marker.__name__!r} " f"({declaration.nodeid})"
                )
                raise
            _apply_role_permissions(self._server, declaration.nodeid, declaration.role_permissions)
            _apply_access_restrictions(
                self._server, declaration.nodeid, declaration.access_restrictions
            )
            created.append(marker)
        for marker in created:
            self._inject_type_children(marker)

    def _inject_type_interfaces(self) -> None:
        for marker in self._inventory.values:
            if not isinstance(marker, type):
                continue
            declaration = vars(marker).get("__o6_declaration__")
            if not isinstance(declaration, TypeDeclaration):
                continue
            for interface in declaration.interfaces:
                try:
                    self._server._add_reference_once(
                        declaration.nodeid,
                        o6.NodeId(interface),
                        o6.NodeId(ns0.reftypes.HasInterface),
                    )
                except o6.StatusCodeError as exc:
                    _logger.debug(
                        "Skipping interface %s on %s: %s", interface, marker.__name__, exc
                    )

    def _inject_type_references(self) -> None:
        for marker in self._inventory.values:
            if not isinstance(marker, type):
                continue
            declaration = vars(marker).get("__o6_declaration__")
            if not isinstance(declaration, TypeDeclaration):
                continue
            for reference in declaration.references:
                target_id: Any = _declaration_nodeid(reference.target)
                if target_id is None:
                    target_id = reference.target
                try:
                    self._server._add_reference_once(
                        declaration.nodeid,
                        target_id,
                        reference.reference_type,
                        forward=not reference.inverse,
                    )
                except o6.StatusCodeError as exc:
                    _logger.debug(
                        "Skipping reference on %s to %s: %s", marker.__name__, target_id, exc
                    )

    def _inject_type_children(self, marker: type) -> None:
        for child in _type_declaration(marker).instances:
            key = (marker, id(child))
            if key in self._created_children:
                continue
            try:
                with _temporarily_concrete(self._server, _template_abstract_types(child)):
                    _server_construction._construct_type_child(self._server, marker, child)
                self._created_children.add(key)
            except o6.StatusCodeError as exc:
                _logger.debug(
                    "Skipping type child %s.%s: %s", marker.__name__, child.browsename, exc
                )

    def _registered_reference_types(self) -> dict[str, list[type]]:
        out: dict[str, list[type]] = {}
        seen: set[type] = set()
        for module in [*self._nodeset_modules, self._inventory.module]:
            shortnames = [info.shortname for info in getattr(module, "__NAMESPACES__", ())]
            if not shortnames:
                shortnames = [module.__name__]
            inventory = _NamespaceInventory(module)
            for marker in inventory.for_nodeclass(ns0.datatypes.NodeClass.REFERENCE_TYPE):
                if marker in seen:
                    continue
                seen.add(marker)
                for shortname in shortnames:
                    out.setdefault(shortname, []).append(marker)
        return out

    def _ordered_markers(
        self,
        nodeclass: Any,
        base_pred: Callable[[type], bool],
    ) -> list[type]:
        markers = self._inventory.for_nodeclass(nodeclass)
        lookup = {str(_type_declaration(marker).nodeid): marker for marker in markers}
        return self._toposort_markers(markers, lookup, base_pred)

    def _toposort_markers(
        self,
        markers: list[type],
        nid_to_marker: dict[str, type],
        base_pred: Callable[[type], bool] = _is_referencetype_base,
    ) -> list[type]:
        marker_set = set(markers)
        prerequisites: dict[type, set[type]] = {}
        for marker in markers:
            dependencies: set[type] = set()
            parent = self._declared_parent(marker, nid_to_marker, base_pred)
            if parent is not None:
                dependencies.add(parent)
            declaration = _type_declaration(marker)
            for child in declaration.instances:
                dependency = nid_to_marker.get(str(_type_target_nodeid(child.typeTarget)))
                if dependency is not None and dependency is not marker:
                    dependencies.add(dependency)
            prerequisites[marker] = dependencies
        emitted: set[type] = set()
        ordered: list[type] = []
        while len(emitted) < len(markers):
            progress = False
            for marker in markers:
                if marker in emitted:
                    continue
                if all(dep not in marker_set or dep in emitted for dep in prerequisites[marker]):
                    ordered.append(marker)
                    emitted.add(marker)
                    progress = True
            if not progress:
                marker = next(candidate for candidate in markers if candidate not in emitted)
                ordered.append(marker)
                emitted.add(marker)
        return ordered

    def _declared_parent(
        self,
        marker: type,
        nid_to_marker: dict[str, type],
        base_pred: Callable[[type], bool] = _is_referencetype_base,
    ) -> type | None:
        for base in marker.__mro__[1:]:
            if base_pred(base) and str(_type_declaration(base).nodeid) in nid_to_marker:
                return base
        return None

    def _parent_nodeid_of(
        self,
        marker: type,
        fallback: o6.NodeId,
        base_pred: Callable[[type], bool] = _is_referencetype_base,
    ) -> o6.NodeId:
        return next(
            (_type_declaration(base).nodeid for base in marker.__mro__[1:] if base_pred(base)),
            fallback,
        )


def _property_nodeid(datatype: o6.NodeId, name: str) -> o6.NodeId:
    """Return the NodeId of a generated Property of a DataType.

    A string NodeId derived from the DataType's NodeId, for example
    ``ns=2;s=i=6003/EnumStrings``: stable across restarts, and it does not
    shift the numeric NodeIds allocated in the namespace.
    """
    identifier = datatype.id
    kind = (
        "i"
        if isinstance(identifier, int)
        else "s" if isinstance(identifier, str) else "b" if isinstance(identifier, bytes) else "g"
    )
    text = str(o6.NodeId(**{kind: identifier}))
    return o6.NodeId(ns=_namespace_index(datatype.ns), s=f"{text}/{name}")


def _template_abstract_types(root: InstanceDeclaration) -> set[o6.NodeId]:
    """Type declarations may contain placeholders with abstract TypeDefinitions."""
    found: set[o6.NodeId] = set()
    pending = [root]
    seen: set[int] = set()
    while pending:
        child = pending.pop()
        if id(child) in seen:
            continue
        seen.add(id(child))
        pending.extend(child.children)
        if isinstance(child.typeTarget, type):
            for marker in child.typeTarget.__mro__:
                declaration = vars(marker).get("__o6_declaration__")
                if isinstance(declaration, TypeDeclaration) and declaration.is_abstract:
                    found.add(declaration.nodeid)
    return found


def _instance_order_key(nodeid: Any) -> o6.NodeId | None:
    try:
        return o6.NodeId(nodeid) if nodeid is not None else None
    except (TypeError, ValueError, OverflowError):
        # Let construction report an unresolvable NodeId at its original root.
        return None


def _ordered_instance_roots(
    roots: list[InstanceDeclaration], owners: dict[o6.NodeId, int]
) -> list[InstanceDeclaration]:
    """Visit ready roots in declaration order, preserving the original order on a cycle."""
    ready: list[int] = []
    dependents: dict[int, list[int]] = {}
    for index, root in enumerate(roots):
        parent = _instance_order_key(root.parent)
        owner = owners.get(parent) if parent is not None else None
        if owner is None:
            ready.append(index)
        else:
            dependents.setdefault(owner, []).append(index)

    if not dependents:
        return roots
    ordered = []
    while ready:
        index = heapq.heappop(ready)
        ordered.append(roots[index])
        for child in dependents.get(index, ()):
            heapq.heappush(ready, child)
    return ordered if len(ordered) == len(roots) else roots


def _materialize_instances(
    server: o6.Server,
    instances: list[Any],
    materialized: dict[int, o6.NodeId] | None = None,
    completed_roots: set[int] | None = None,
) -> None:
    """Materialize the registered roots of a namespace in *server*."""
    roots = list(
        {
            id(declaration): declaration
            for instance in instances
            for declaration in (_instance_declaration(instance),)
        }.values()
    )
    owners: dict[o6.NodeId, int] = {}
    children_by_parent: dict[str, list[InstanceDeclaration]] = {}
    seen_declarations: set[int] = set()
    for index, root in enumerate(roots):
        pending = [root]
        while pending:
            declaration = pending.pop()
            if id(declaration) in seen_declarations:
                continue
            seen_declarations.add(id(declaration))
            nodeid = _instance_order_key(declaration.nodeid)
            if nodeid is not None:
                owners[nodeid] = index
            if declaration.parent is not None:
                children_by_parent.setdefault(str(declaration.parent), []).append(declaration)
            pending.extend(declaration.children)

    if materialized is None:
        materialized = {}
    if completed_roots is None:
        completed_roots = set()

    def abstract_mandatory_types(type_nodeid: Any) -> set[o6.NodeId]:
        found: set[o6.NodeId] = set()
        pending = [str(type_nodeid)]
        seen_parents: set[str] = set()
        while pending:
            parent_id = pending.pop()
            if parent_id in seen_parents:
                continue
            seen_parents.add(parent_id)
            for child in children_by_parent.get(parent_id, ()):
                if child.modelling_rule is None or _resolved_modelling_rule(
                    child.modelling_rule
                ) != o6.NodeId("i=78"):
                    continue
                marker = child.typeTarget if isinstance(child.typeTarget, type) else None
                type_declaration = (
                    vars(marker).get("__o6_declaration__") if isinstance(marker, type) else None
                )
                if isinstance(type_declaration, TypeDeclaration) and type_declaration.is_abstract:
                    found.add(type_declaration.nodeid)
                child_nodeid = child.nodeid
                if child_nodeid is not None:
                    pending.append(str(child_nodeid))
        return found

    def nested_abstract_bases(declaration: Any) -> set[o6.NodeId]:
        """Abstract bases temporarily crossed by explicit concrete children.

        open62541 completes inherited Mandatory children before applying a
        subtype's concrete override.  A generated ``references=[...]`` tree
        supplies that override explicitly, so permit construction through its
        abstract base only for the duration of the enclosing instance add.
        """
        found: set[o6.NodeId] = set()
        pending = list(declaration.children)
        seen: set[int] = set()
        while pending:
            child = pending.pop()
            if id(child) in seen:
                continue
            seen.add(id(child))
            marker = child.typeTarget if isinstance(child.typeTarget, type) else None
            if isinstance(marker, type):
                for base in marker.__mro__[1:]:
                    type_declaration = vars(base).get("__o6_declaration__")
                    if (
                        isinstance(type_declaration, TypeDeclaration)
                        and type_declaration.is_abstract
                    ):
                        found.add(type_declaration.nodeid)
            pending.extend(child.children)
        return found

    roots = _ordered_instance_roots(roots, owners)
    for declaration in roots:
        if id(declaration) in completed_roots:
            continue
        parent = declaration.parent
        is_root = parent is None
        browse_name = declaration.browsename
        parent_nid: o6.NodeIdLike
        if parent is None:
            # AddNodes requires a hierarchical construction parent. Remove this
            # temporary Organizes edge immediately after the node is finished.
            parent_nid = o6.NodeId(_OBJECTS_FOLDER)
        else:
            parent_nid = o6.NodeId(parent)

        marker = declaration.typeTarget if isinstance(declaration.typeTarget, type) else None
        type_declaration = (
            vars(marker).get("__o6_declaration__") if isinstance(marker, type) else None
        )
        relaxed_types = (
            abstract_mandatory_types(type_declaration.nodeid)
            if isinstance(type_declaration, TypeDeclaration)
            else set()
        )
        relaxed_types.update(nested_abstract_bases(declaration))
        if id(declaration) in materialized:
            live = materialized[id(declaration)]
        else:
            attempt: dict[int, o6.NodeId] = {}
            with _temporarily_concrete(server, relaxed_types):
                try:
                    if is_root:
                        live = _construct_declaration(
                            server,
                            parent_nid,
                            declaration,
                            attempt,
                            o6.NodeId(_ORGANIZES),
                        )
                    else:
                        live = _construct_declaration(server, parent_nid, declaration, attempt)
                except Exception as exc:
                    exc.add_note(
                        f"while materializing declared instance {browse_name!r} "
                        f"({declaration.nodeid})"
                    )
                    raise
            materialized.update(attempt)
        if is_root and not isinstance(declaration.attributes, MethodSpec):
            server.deleteReferenceLegacy(
                o6.NodeId(_OBJECTS_FOLDER),
                getattr(live, "nodeId", live),
                o6.NodeId(_ORGANIZES),
            )

        completed_roots.add(id(declaration))

    _materialize_instance_references(server, roots, materialized)


def _materialize_instance_references(
    server: o6.Server,
    declarations: list[InstanceDeclaration],
    materialized: dict[int, o6.NodeId] | None = None,
) -> None:
    """Add explicit edges after their owning declaration trees are published."""
    materialized = materialized or {}
    pending = list(declarations)
    seen: set[int] = set()
    while pending:
        declaration = pending.pop()
        if id(declaration) in seen:
            continue
        seen.add(id(declaration))
        pending.extend(declaration.children)
        source: Any = materialized.get(id(declaration))
        if source is None:
            source = _declaration_nodeid(declaration)
        if source is None:
            continue
        for reference in declaration.references:
            target = reference.target
            try:
                target_declaration: Any = _instance_declaration(target)
            except TypeError:
                target_declaration = target
            target_id: Any = materialized.get(id(target_declaration))
            if target_id is None:
                raw_target: Any = _declaration_nodeid(target)
                if raw_target is None:
                    raw_target = target
                target_id = (
                    raw_target
                    if isinstance(raw_target, o6.ExpandedNodeId)
                    else o6.NodeId(raw_target)
                )
            try:
                server._add_reference_once(
                    source,
                    target_id,
                    reference.reference_type,
                    forward=not reference.inverse,
                )
            except Exception as exc:
                exc.add_note(
                    f"while adding reference {source} --[{reference.reference_type}]--> "
                    f"{target_id} (inverse={reference.inverse})"
                )
                raise
