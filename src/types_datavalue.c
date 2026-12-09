/* Copyright 2026 (c) o6 Automation GmbH */
/* SPDX-License-Identifier: AGPL-3.0-or-later
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Affero General Public License as published
 * by the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU Affero General Public License for more details.
 *
 * You should have received a copy of the GNU Affero General Public License
 * along with this program. If not, see <https://www.gnu.org/licenses/>.
 */

#include <open62541/types.h>
#define NO_IMPORT_ARRAY
#include "types_internal.h"
#include "utils.h"
#include <numpy/arrayobject.h>
#include <numpy/arrayscalars.h>

/* Release the native Variant once no read converts it any more.
 *
 * A read converts the Variant in place, and the conversion can run Python
 * code, so another thread can read or assign the value meanwhile. The
 * Variant is cleared only when no conversion is in progress and it is no
 * longer needed: a Python value is published, or the value was removed. */
static void
pyUADataValue_releaseVariant(PyUADataValue *dv) {
    if(dv->converting == 0 && (dv->value || !dv->dv.hasValue))
        UA_Variant_clear(&dv->dv.value);
}

static PyObject *
pyUADataValue_get_value(PyObject *self, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(dv->value) {
        Py_INCREF(dv->value);
        return dv->value;
    }
    if(!dv->dv.hasValue || !dv->dv.value.type) {
        Py_RETURN_NONE;
    }

    dv->converting++;
    PyObject *value = UA2PY(&dv->dv.value, &UA_TYPES[UA_TYPES_VARIANT], NULL);
    dv->converting--;

    /* Another read may have published its conversion meanwhile, or an
     * assignment replaced or removed the value. Then that state stands and
     * this conversion is a read from before it. */
    if(value && dv->value) {
        Py_INCREF(dv->value);
        Py_SETREF(value, dv->value);
    } else if(value && dv->dv.hasValue) {
        Py_INCREF(value);
        dv->value = value;
    }
    pyUADataValue_releaseVariant(dv);
    return value;
}

static int
pyUADataValue_set_value(PyObject *self, PyObject *value, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;

    // If none, remove any preexisting value
    if(!value || value == Py_None) {
        dv->dv.hasValue = false;
        pyUADataValue_releaseVariant(dv);
        Py_CLEAR(dv->value);
        return 0;
    }

    // Check if the types can be used for the variant
    PyUATypeMatch match = PY2UAMatch(value);
    if(!match.uaType) {
        PyErr_SetString(PyExc_TypeError, "Cannot convert to an OPC UA Variant");
        return -1;
    }

    // Set a new value. The previous one is released last, as releasing it
    // can run Python code that reads this DataValue.
    PyObject *previous = dv->value;
    Py_INCREF(value);
    dv->value = value;
    dv->dv.hasValue = true;
    pyUADataValue_releaseVariant(dv);
    Py_XDECREF(previous);
    return 0;
}

static PyObject *
pyUADataValue_get_status(PyObject *self, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!dv->dv.hasStatus) {
        // Per OPC UA spec, an absent StatusCode is implicitly Good.
        UA_StatusCode good = UA_STATUSCODE_GOOD;
        return UA2PY(&good, &UA_TYPES[UA_TYPES_STATUSCODE], NULL);
    }
    return UA2PY(&dv->dv.status, &UA_TYPES[UA_TYPES_STATUSCODE], NULL);
}

static int
pyUADataValue_set_status(PyObject *self, PyObject *value, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!value || value == Py_None) {
        dv->dv.hasStatus = false;
        dv->dv.status = UA_STATUSCODE_GOOD;
        return 0;
    }
    PyObject *out = PY2UA_statuscode(value, &dv->dv.status);
    if(out)
        dv->dv.hasStatus = true;
    return (out) ? 0 : -1;
}

static int
pyUADataValue_set_server_timestamp(PyObject *self, PyObject *value, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!value || value == Py_None) {
        dv->dv.hasServerTimestamp = false;
        dv->dv.serverTimestamp = 0;
        return 0;
    }
    PyObject *out = PY2UA_datetime(value, &dv->dv.serverTimestamp);
    if(out)
        dv->dv.hasServerTimestamp = true;
    return (out) ? 0: -1;
}

static PyObject*
pyUADataValue_get_server_timestamp(PyObject *self, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!dv->dv.hasServerTimestamp)
        Py_RETURN_NONE;
    return UA2PY(&dv->dv.serverTimestamp, &UA_TYPES[UA_TYPES_DATETIME], NULL);
}

static int
pyUADataValue_set_server_picoseconds(PyObject *self, PyObject *value, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!value || value == Py_None) {
        dv->dv.hasServerPicoseconds = false;
        dv->dv.serverPicoseconds = 0;
        return 0;
    }
    PyObject *out = PY2UA(value, &dv->dv.serverPicoseconds, &UA_TYPES[UA_TYPES_UINT16], NULL, NULL);
    if(out)
        dv->dv.hasServerPicoseconds = true;
    return (out) ? 0: -1;
}

static PyObject*
pyUADataValue_get_server_picoseconds(PyObject *self, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!dv->dv.hasServerPicoseconds)
        Py_RETURN_NONE;
    return PyArray_Scalar(&dv->dv.serverPicoseconds, PyArray_DescrFromType(NPY_UINT16), NULL);
}

static PyObject*
pyUADataValue_get_source_timestamp(PyObject *self, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!dv->dv.hasSourceTimestamp)
        Py_RETURN_NONE;
    return UA2PY(&dv->dv.sourceTimestamp, &UA_TYPES[UA_TYPES_DATETIME], NULL);
}

static int
pyUADataValue_set_source_timestamp(PyObject *self, PyObject *value, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!value || value == Py_None) {
        dv->dv.hasSourceTimestamp = false;
        dv->dv.sourceTimestamp = 0;
        return 0;
    }
    PyObject *out = PY2UA_datetime(value, &dv->dv.sourceTimestamp);
    if(out)
        dv->dv.hasSourceTimestamp = true;
    return (out) ? 0: -1;
}

static PyObject *
pyUADataValue_get_source_picoseconds(PyObject *self, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!dv->dv.hasSourcePicoseconds)
        Py_RETURN_NONE;
    return PyArray_Scalar(&dv->dv.sourcePicoseconds, PyArray_DescrFromType(NPY_UINT16), NULL);
}

static int
pyUADataValue_set_source_picoseconds(PyObject *self, PyObject *value, void *closure) {
    PyUADataValue *dv = (PyUADataValue*)self;
    if(!value || value == Py_None) {
        dv->dv.hasSourcePicoseconds = false;
        dv->dv.sourcePicoseconds = 0;
        return 0;
    }
    PyObject *out = PY2UA(value, &dv->dv.sourcePicoseconds, &UA_TYPES[UA_TYPES_UINT16], NULL, NULL);
    if(out)
        dv->dv.hasSourcePicoseconds = true;
    return (out) ? 0: -1;
}

static PyObject *
pyUADataValue_str_payload(PyObject *self) {
    PyObject *parts = PyList_New(0);
    if(!parts)
        return NULL;

    // Add value
    PyObject *part;
    PyObject *value = pyUADataValue_get_value(self, NULL);
    if(value && (part = PyUnicode_FromFormat("value=%S, ", value))) {
        PyList_Append(parts, part);
        Py_DECREF(part);
    }
    Py_XDECREF(value);

    // Add status
    PyObject *status = pyUADataValue_get_status(self, NULL);
    if(status && (part = PyUnicode_FromFormat("status=%S, ", status))) {
        PyList_Append(parts, part);
        Py_DECREF(part);
    }
    Py_XDECREF(status);

    // Add source_timestamp
    PyObject *source_timestamp = pyUADataValue_get_source_timestamp(self, NULL);
    if(source_timestamp && (part = PyUnicode_FromFormat("sourceTimestamp=%S, ", source_timestamp))) {
        PyList_Append(parts, part);
        Py_DECREF(part);
    }
    Py_XDECREF(source_timestamp);

    // Add server_timestamp
    PyObject *server_timestamp = pyUADataValue_get_server_timestamp(self, NULL);
    if(server_timestamp && (part = PyUnicode_FromFormat("serverTimestamp=%S, ", server_timestamp))) {
        PyList_Append(parts, part);
        Py_DECREF(part);
    }
    Py_XDECREF(server_timestamp);

    // Add source_picoseconds
    PyObject *source_picoseconds = pyUADataValue_get_source_picoseconds(self, NULL);
    if(source_picoseconds && (part = PyUnicode_FromFormat("sourcePicoseconds=%S, ", source_picoseconds))) {
        PyList_Append(parts, part);
        Py_DECREF(part);
    }
    Py_XDECREF(source_picoseconds);

    // Add server_picoseconds
    PyObject *server_picoseconds = pyUADataValue_get_server_picoseconds(self, NULL);
    if(server_picoseconds && (part = PyUnicode_FromFormat("serverPicoseconds=%S", server_picoseconds))) {
        PyList_Append(parts, part);
        Py_DECREF(part);
    }
    Py_XDECREF(server_picoseconds);

    // Join parts
    PyObject *sep = PyUnicode_New(0,0);
    PyObject *result = PyUnicode_Join(sep, parts);
    Py_XDECREF(sep);
    Py_DECREF(parts);
    return result;
}

PyObject *
pyUADataValue_str(PyObject *self) {
    PyObject *str = pyUADataValue_str_payload(self);
    if(!str)
        return NULL;
    PyObject *result = PyUnicode_FromFormat("DataValue(%U)", str);
    Py_DECREF(str);
    return result;
}

PyObject *
pyUADataValue_repr(PyObject *self) {
    PyObject *str = pyUADataValue_str_payload(self);
    if(!str)
        return NULL;
    PyObject *result = PyUnicode_FromFormat("%s(%U)", Py_TYPE(self)->tp_name, str);
    Py_DECREF(str);
    return result;
}

void
pyUADataValue_dealloc(PyObject *self) {
    PyUADataValue *dv = (PyUADataValue*)self;
    UA_DataValue_clear(&dv->dv);
    Py_XDECREF(dv->value);
    pyUABuiltin_dealloc(self);
}

int
pyUADataValue_traverse(PyObject *self, visitproc visit, void *arg) {
    PyUADataValue *dv = (PyUADataValue*)self;
    Py_VISIT(dv->value);
    return 0;
}

int
pyUADataValue_clear(PyObject *self) {
    PyUADataValue *dv = (PyUADataValue*)self;
    Py_CLEAR(dv->value);
    return 0;
}

int
pyUADataValue_init(PyObject *self, PyObject *args, PyObject *kwds) {
    // Initialize
    PyUADataValue *dv = (PyUADataValue*)self;
    UA_Variant variant = dv->dv.value;
    UA_DataValue_init(&dv->dv);
    dv->dv.value = variant;
    PyObject *previous = dv->value;
    dv->value = NULL;
    pyUADataValue_releaseVariant(dv);
    Py_XDECREF(previous);
    
    // Parse arguments
    static char *kwlist[] = {"value", "status", "sourceTimestamp", "serverTimestamp",
                             "sourcePicoseconds", "serverPicoseconds", NULL};
    PyObject *value = NULL, *status = NULL, *source_timestamp = NULL,
        *server_timestamp = NULL, *source_picoseconds = NULL, *server_picoseconds = NULL;
    
    if(!PyArg_ParseTupleAndKeywords(args, kwds, "|OOOOOO", kwlist,
                                    &value, &status, &source_timestamp, &server_timestamp,
                                    &source_picoseconds, &server_picoseconds))
        return -1;
    
    // Set arguments
    if(value && pyUADataValue_set_value(self, value, NULL) < 0)
        return -1;
    
    if(status && pyUADataValue_set_status(self, status, NULL) < 0)
        return -1;
    
    if(source_timestamp && pyUADataValue_set_source_timestamp(self, source_timestamp, NULL) < 0)
        return -1;

    if(source_picoseconds && pyUADataValue_set_source_picoseconds(self, source_picoseconds, NULL) < 0)
        return -1;
    
    if(server_timestamp && pyUADataValue_set_server_timestamp(self, server_timestamp, NULL) < 0)
        return -1;

    if(server_picoseconds && pyUADataValue_set_server_picoseconds(self, server_picoseconds, NULL) < 0)
        return -1;
    
    return 0;
}

PyObject *
PY2UA_datavalue(PyObject *obj, UA_DataValue *datavalue, const UA_NamespaceMapping *nsMapping, const UA_DataTypeArray *customDataTypes) {
    if(obj == Py_None) {
        UA_DataValue_init(datavalue);
        return Py_None;
    }

    // Has to be a datavalue object
    if(Py_TYPE(obj) != pyUADataValue) {
        PyErr_Format(PyExc_TypeError, "Expected DataValue object, got %s",
                     Py_TYPE(obj)->tp_name);
        return NULL;
    }

    PyObject *out = NULL;
    PyUADataValue *dv = (PyUADataValue*)obj;
    PyObject *value = dv->value;
    if(value) {
        /* The native Variant can still be in place while a read converts
         * it, so it must not leak into the copy. The conversion can run
         * Python code that assigns a new value, so it holds its own
         * reference. */
        UA_DataValue tmp = dv->dv;
        UA_Variant_init(&tmp.value);
        Py_INCREF(value);
        out = PY2UA_variant(value, &tmp.value);
        Py_DECREF(value);
        if(!out)
            return NULL;
        tmp.hasValue = true;
        *datavalue = tmp;
    } else {
        UA_StatusCode res = UA_DataValue_copy(&dv->dv, datavalue);
        if(res != UA_STATUSCODE_GOOD) {
            PyErr_SetString(PyExc_RuntimeError, "Failed to copy DataValue");
            return NULL;
        }
    }
    /* Apply namespace mapping to the just-populated DataValue (covers
     * NodeId / QualifiedName fields inside the variant payload). */
    if(nsMapping) {
        const UA_DataType *type = &UA_TYPES[UA_TYPES_DATAVALUE];
        UA_StatusCode status = mapNamespacePy2UA(datavalue, &type, nsMapping, customDataTypes);
        if(status != UA_STATUSCODE_GOOD) {
            UA_DataValue_clear(datavalue);
            return PyErr_StatusCode(status);
        }
    }
    return Py_None;
}

static PyObject *
pyUADataValue_get_has_metadata(PyObject *self, void *closure) {
    UA_DataValue *dv = &((PyUADataValue *)self)->dv;
    return PyBool_FromLong(dv->hasStatus || dv->hasSourceTimestamp ||
                          dv->hasServerTimestamp || dv->hasSourcePicoseconds ||
                          dv->hasServerPicoseconds);
}

bool
pyUADataValue_needsArrayType(PyObject *self) {
    /* A received DataValue can still hold its native typed Variant. Reading
     * its Python value here would discard that type for empty object arrays. */
    PyObject *value = ((PyUADataValue*)self)->value;
    if(!value || !PySequence_Check(value) || PyUnicode_Check(value) || PyBytes_Check(value))
        return false;
    Py_INCREF(value);
    bool empty;
    if(PyArray_Check(value)) {
        PyArrayObject *arr = (PyArrayObject*)value;
        empty = PyArray_TYPE(arr) == NPY_OBJECT && PyArray_SIZE(arr) == 0;
    } else {
        Py_ssize_t len = PySequence_Size(value);
        if(len < 0)
            PyErr_Clear();
        empty = len == 0;
    }
    if(empty)
        empty = !PyObject_HasAttrString(value, "__o6_element_type__");
    empty = empty && value == ((PyUADataValue*)self)->value;
    Py_DECREF(value);
    return empty;
}

const UA_DataType *
builtinWriteArrayType(const UA_NodeId *dataType) {
    const UA_DataType *type = UA_findDataType(dataType);
    if(!type || type->typeKind > UA_DATATYPEKIND_DIAGNOSTICINFO ||
       type->typeKind == UA_DATATYPEKIND_VARIANT ||
       type->typeKind == UA_DATATYPEKIND_EXTENSIONOBJECT)
        return NULL;
    return type;
}

static PyObject *
pyUADataValue_get_needs_array_type(PyObject *self, void *closure) {
    return PyBool_FromLong(pyUADataValue_needsArrayType(self));
}

static PyObject *
pyUADataValue_with_array_type(PyObject *self, PyObject *dataType) {
    if(Py_TYPE(dataType) != pyUANodeId) {
        PyErr_SetString(PyExc_TypeError, "Expected a DataType NodeId");
        return NULL;
    }
    const UA_DataType *type = builtinWriteArrayType(&((PyUABuiltin*)dataType)->nodeId);
    /* The caller can change the payload while the remote Read is pending. */
    if(!type || !pyUADataValue_needsArrayType(self))
        return Py_NewRef(self);
    PyUADataValue *copy = (PyUADataValue*)pyUADataValue->tp_alloc(pyUADataValue, 0);
    if(!copy)
        return NULL;
    if(!PY2UA_datavalue(self, &copy->dv, NULL, NULL)) {
        Py_DECREF(copy);
        return NULL;
    }
    if(copy->dv.value.data == UA_EMPTY_ARRAY_SENTINEL &&
       copy->dv.value.type == &UA_TYPES[UA_TYPES_EXTENSIONOBJECT])
        copy->dv.value.type = type;
    return (PyObject*)copy;
}

PyMethodDef pyUADataValue_methods[] = {
    {"__deepcopy__", (PyCFunction)pyUA_deepcopy, METH_O, NULL},
    {"_with_array_type", pyUADataValue_with_array_type, METH_O, NULL},
    {NULL}
};

PyGetSetDef pyUADataValue_getsets[] = {
    {"_needs_array_type", pyUADataValue_get_needs_array_type, NULL, NULL, NULL},
    {"_has_metadata", pyUADataValue_get_has_metadata, NULL,
     "Whether status or timestamp fields are explicitly present", NULL},
    {"value", pyUADataValue_get_value, pyUADataValue_set_value, "The value as a Variant", NULL},
    {"status", pyUADataValue_get_status, pyUADataValue_set_status, "The status code", NULL},
    {"sourceTimestamp", pyUADataValue_get_source_timestamp,
                         pyUADataValue_set_source_timestamp, "Source timestamp", NULL},
    {"serverTimestamp", pyUADataValue_get_server_timestamp,
                         pyUADataValue_set_server_timestamp, "Server timestamp", NULL},
    {"sourcePicoseconds", pyUADataValue_get_source_picoseconds,
                           pyUADataValue_set_source_picoseconds, "Source picoseconds", NULL},
    {"serverPicoseconds", pyUADataValue_get_server_picoseconds,
                           pyUADataValue_set_server_picoseconds, "Server picoseconds", NULL},
    {NULL}
};
