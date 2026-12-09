# Registry and Namespace Mapping

`o6.ns` is the process-wide namespace registry. It associates namespace
URIs with shortnames, scopes, versions, and Python modules. A module can hold
only a namespace's identity or also contain model declarations.

## Process indices and server indices

A server's NamespaceArray assigns its local namespace indices. The `o6.ns`
registry assigns process-wide indices independently. Clients and servers
translate between them when exchanging namespace-bearing values:

```mermaid
flowchart LR
    P[Python NodeId: global index] --> M[Endpoint namespace mapping]
    M --> U[OPC UA NodeId: endpoint-local index]
    U --> M
    M --> P
```

For example, suppose DI has process index `7`, but a server publishes its URI
at local index `2`. Python uses `ns=di;i=5001`, internally index `7`; the client
sends `ns=2;i=5001` to that server. Received namespace indices are translated
back. Writing `ns=2;i=5001` in Python would select process entry `2`, which may
be a different namespace. These numbers are illustrative, not DI constants.

There are two reserved cases:

- `ns=0` always identifies the OPC UA standard namespace.
- `ns=1` is an application-local alias. In a client operation it means
  namespace 1 of that client's server; in a server operation it means that
  local server's namespace 1. A standalone `NodeId("ns=1;...")` does not
  identify a particular server.

These rules also apply to QualifiedNames and namespace-bearing values nested
inside structures. Prefer registered shortnames or URIs in application code.
Do not persist process indices as portable identifiers: store the URI and
identifier, then resolve them in the current process.

An ID copied from another OPC UA browser can use different numeric indices.
Use its namespace URI instead, for example
`nsu=http://opcfoundation.org/UA/DI/;i=5001`. For a convenient shortname, look up
the URI in the registry:

```python
import o6

for namespace in o6.ns.filter(uri="http://opcfoundation.org/UA/DI/"):
    print(namespace.shortname)              # di
```

A client registers unknown namespace URIs on connection. If several entries
share a URI, use [scope or version](#scope-and-version-in-identifiers) to select
one. NodeIds returned by this SDK are already mapped and can be reused directly.

## Identity and lookup

| Field | Meaning |
|---|---|
| Shortname | Registry name, such as `di`; unique in the process and never released. See [compiled model shortnames](../../information-model-authoring/compiling-nodesets.md#step-2-use-it). |
| URI | Namespace identity exchanged with peers. |
| Version | Model version associated with a registration. |
| Scope | Separates shared definitions from client- or endpoint-specific identities. |
| Index | Process-wide numeric slot; index 1 is reserved for the application-local alias. |

```python
import o6

print(o6.ns)                         # Registered names and metadata.
namespace = o6.ns.di
assert o6.ns[namespace.index] is namespace
declaration = o6.ns["ns=di;i=5001"]
node_id = o6.NodeId("ns=di;i=5001")
browse_name = o6.QualifiedName("ns=di;DeviceSet")
```

Attribute lookup returns a namespace module; numeric lookup returns the
module at a process index. NodeId lookup in `o6.ns` returns a model declaration,
not a live server node. Identity registration alone supplies no declarations;
use `client[node_id]` for a live node.

### Scope and version in identifiers

The `nsu=` form of `o6.NodeId` and `o6.QualifiedName` accepts the SDK syntax
`<uri>@<scope>!<version>`. Scope and version are optional filters on existing
registrations; they do not change the URI sent to the server, load a model,
or ask a server to switch model versions.

For example, select the installed DI registration explicitly:

```python
from o6.ns import di

node_id = o6.NodeId(f"nsu={di.uri}@{di.scope}!{di.version};i=5001")
assert node_id == o6.NodeId("ns=di;i=5001")
```

Use `o6.ns.filter(uri=uri)` to inspect the available entries. Its optional
`scope=` and `version=` filters combine with AND. A qualified URI must match
exactly one registration. When a bare URI matches several registrations, the
SDK prefers the sole global registration. Otherwise, if all matches share a
version, it uses the lowest process index. Each client maps that index to its
server by URI. If versions differ and there is no sole global registration,
qualify the URI or use a registered shortname.

Shared model definitions use scope `::global`. Automatically discovered
namespaces use the server's advertised ApplicationUri as their scope.

#### One URI on two servers

Suppose clients named `west` and `east` both read a node called `Temperature`
in the namespace `urn:plant`. To try the strings offline, register both copies
of the namespace in a fresh Python process.

```python
import o6

o6.ns.register("west_plant", "urn:plant", scope="west", version="1.0")
o6.ns.register("east_plant", "urn:plant", scope="east", version="1.0")
```

Pass the namespace URI as the Python keyword `nsu` and the string identifier
as `s`, or pass the entire NodeId as one string. Both forms resolve the same
namespace token, including any scope and version qualifiers.

```python
node = o6.NodeId(nsu="urn:plant", s="Temperature")
assert node == o6.NodeId("nsu=urn:plant;s=Temperature")

east_node = o6.NodeId(nsu="urn:plant@east!1.0", s="Temperature")
assert east_node == o6.NodeId("nsu=urn:plant@east!1.0;s=Temperature")
```

| Arguments passed to `o6.NodeId(...)` | Result |
| --- | --- |
| `nsu="urn:plant", s="Temperature"` | `west_plant`. Both entries have version `1.0`, and the first registration has the lower process index. |
| `nsu="urn:plant@east", s="Temperature"` | `east_plant`. Only this entry has scope `east`. |
| `nsu="urn:plant@east!1.0", s="Temperature"` | `east_plant`. Exactly one entry matches both qualifiers. |
| `nsu="urn:plant!1.0", s="Temperature"` | `KeyError`. Both entries match the explicit version. |
| `"nsu=urn:plant!1.0;s=Temperature"` | `TypeError`. The string parser reports the same ambiguity. |
| `"ns=east_plant;s=Temperature"` | `east_plant`, selected directly by shortname. |

The client making the read determines which server answers. If the west server
publishes `urn:plant` at index 2 and the east server at index 5,
`west.read("nsu=urn:plant;s=Temperature")` reads `ns=2;s=Temperature` on west.
The same string passed to `east.read(...)` reads `ns=5;s=Temperature` on east.

#### Adding a global model

Continue the example by registering version `2.0` globally.

```python
o6.ns.register("plant_v2", "urn:plant", version="2.0")
```

Now `"nsu=urn:plant;s=Temperature"` selects `plant_v2` because it is the sole
global registration. If you also register a global version `3.0`, that same
string raises `TypeError`. Use `"nsu=urn:plant!2.0;s=Temperature"` to select
`plant_v2`, or `"nsu=urn:plant@east;s=Temperature"` to select `east_plant`.

## Namespaces and NodeIds

On a normal client connection, the SDK reads the server's application identity
and NamespaceArray and establishes the mapping:

- Namespace 1 has a permanent registration for its URI under the server's
  ApplicationUri. You can still pass `ns=1` to a connected client.
- For indices 2 and above, the client looks for model registrations in its
  own name scope or `::global`. When neither has a model, it creates or
  reuses a discovered entry under the server's ApplicationUri.
- If several versions match, the client first looks for the version in the
  server's NamespaceMetadata. Among the remaining candidates it prefers
  an explicit client-name scope, then the highest version within a scope.

Clients connecting to the same application reuse the same discovered entries
across disconnects and endpoint changes. Earlier releases generated names
such as `client1_ns1` and `client1_plant`. Use `ns=1` for the application
namespace or `nsu=<uri>` for a model. To inspect the registered module, use
the `ns` of a returned NodeId or BrowseName:

```python
# Fragment inside a connected client's context; the Variable must exist.
name = client.read("ns=1;s=IntegerVariable", attr="BrowseName")
print(name.ns.shortname, name.ns.uri, name.ns.scope)
```

A metadata-only registration is enough to browse nodes and read or write
built-in values. It does not teach the decoder an unknown structure layout;
see [Unknown namespaces and structured values](loading-and-using-nodesets.md#unknown-namespaces-and-structured-values).

If a connected server adds namespaces at runtime, call
`client.updateRemoteNamespaces()` before using them; await it in async code.
A failed refresh preserves the previous mapping, and an unchanged mapping
is not rebuilt. Registration entries remain in `o6.ns` after disconnect.
The optional [Namespace matching](../../implementation-details/namespace-matching.md)
page explains the selection algorithm.

## Packaged models

Packaged companion models register their namespace identities when `o6` is
imported; their declarations load lazily. Access them through
`o6.ns.<shortname>`. A server publishes a model with `server.ns.append(...)`;
a client has no append step. See
[Loading & Using Nodesets](loading-and-using-nodesets.md) for datatype loading
and model publication.
