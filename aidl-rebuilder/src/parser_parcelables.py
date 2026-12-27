#!/usr/bin/env python3
"""Parse Parcelable classes from deodexed .smali files.

Extracts field names, types, and serialization order by analyzing
the writeToParcel() method body. Requires fully deodexed smali
(no invoke-virtual-quick or iget-quick opcodes).
"""

import dataclasses
import logging
import os
import re

from utils import read_file_lines
from models_parcelable import Parcelable, ParcelableEntry, ParcelableEntryPart
from parser_jvm_types import (
    PRIMITIVES,
    parse_jvm_type_erased,
    parse_jvm_type_generic,
    parse_jvm_type_list_erased,
)
from utils import find_line
from parser_smali import (
    match_method,
    SmaliConstInstruction,
    match_array_length,
    match_const,
    match_iget,
    match_implements,
    match_invoke_interface,
    match_invoke_virtual,
    match_move_result,
    parse_class_directive,
    parse_field_generic_types,
)

logger = logging.getLogger(__name__)


# Matches the writeToParcel public method declaration
# Example: `.method public writeToParcel(Landroid/os/Parcel;I)V`
# Example: `.method public final writeToParcel(Landroid/os/Parcel;I)V`
_METHOD_WRITE_TO_PARCEL_RE = re.compile(r"^\.method\s+public\s+(?:final\s+)?writeToParcel\(Landroid/os/Parcel;I\)V")

# Matches an invoke-virtual getter call (get* or is* method with no arguments).
# Captures:
#   (1) register (the object the getter is called on),
#   (2) owner class (JVM class path),
#   (3) method name (full name including the 'get' or 'is' prefix, e.g. "getAppId"),
#   (4) JVM return type descriptor.
# Example: `invoke-virtual {p0}, Lcom/example/MyClass;->getAppId()I`
# Example: `invoke-virtual {p0}, Lcom/example/MyClass;->getName()Ljava/lang/String;`
_GETTER_RE = re.compile(
    r"invoke-virtual\s+\{"
    r"(\w+)"
    r"\},\s*L"
    r"([^;]+)"
    r";->"
    r"((?:get|is)\w+)"
    r"\(\)"
    r"(.+)"
)

# Matches the boxing of a primitive into its wrapper class.
# Captures:
#   (1) register holding the primitive (the first of two for long and double),
#   (2) wrapper class simple name.
# Example: `invoke-static {v1}, Ljava/lang/Boolean;->valueOf(Z)Ljava/lang/Boolean;`
# Example: `invoke-static {v2, v3}, Ljava/lang/Long;->valueOf(J)Ljava/lang/Long;`
_BOXING_RE = re.compile(
    r"^invoke-static\s+\{(\w+)(?:,\s*\w+)?\},\s*"
    r"Ljava/lang/(Boolean|Byte|Character|Short|Integer|Long|Float|Double);->valueOf"
    r"\([ZBCSIJFD]\)Ljava/lang/\2;"
)

# Matches an invoke-virtual call to a Parcel.writeXxx() method.
# Generic type parameters are erased by the time they appear here, e.g., `List<Foo>` devolves to `List`.
# Captures:
#   (1) register list,
#   (2) write method name.
# Example: `invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V`
# Example: `invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V`
# Example: `invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeTypedList(Ljava/util/List;)V`
_PARCEL_WRITE_RE = re.compile(
    r"invoke-virtual\s+\{"
    r"([^}]+)"
    r"\},\s*Landroid/os/Parcel;->"
    r"(\w+)"
    r"\("
)


# Matches a conditional branch that tests one register against zero.
# Captures:
#   (1) the tested register.
# Example: `if-eqz v0, :cond_17`
# Example: `if-nez v2, :cond_3`
_IF_ZERO_TEST_RE = re.compile(r"^if-(?:eqz|nez)\s+(\w+),")

# Matches a new-array instruction.
# Captures:
#   (1) destination register (receives the array),
#   (2) size register,
#   (3) JVM array type descriptor.
# Example: `new-array v0, v1, [Z`
_NEW_ARRAY_RE = re.compile(r"^new-array\s+(\w+),\s*(\w+),\s*(\S+)")

# Matches an aput-boolean instruction.
# Captures:
#   (1) value register,
#   (2) array register,
#   (3) index register.
# Example: `aput-boolean v2, v0, v1`
_APUT_BOOLEAN_RE = re.compile(r"^aput-boolean\s+(\w+),\s*(\w+),\s*(\w+)")

# Matches a smali super directive.
# Captures:
#   (1) JVM class path of the superclass.
# Example: `.super Lcom/example/BaseData;`
_SUPER_RE = re.compile(r"^\.super\s+L([^;]+);")

# Matches a method descriptor that takes no arguments.
# Captures:
#   (1) method name,
#   (2) JVM return type descriptor.
# Example: `getAppId()I`
_NO_ARG_DESCRIPTOR_RE = re.compile(r"^(\w+)\(\)(\S+)$")

# Matches a return instruction that returns a register.
# Captures:
#   (1) returned register.
# Example: `return v0`
# Example: `return-object v0`
_RETURN_VALUE_RE = re.compile(r"^return(?:-wide|-object)?\s+(\w+)$")

# Matches a check-cast instruction.
# Captures:
#   (1) register,
#   (2) JVM type descriptor.
# Example: `check-cast v2, Ljava/lang/Integer;`
_CHECK_CAST_RE = re.compile(r"^check-cast\s+(\w+),\s*(\S+)")

# Matches the construction of an ObjectOutputStream around another stream.
# Captures:
#   (1) register of the ObjectOutputStream,
#   (2) register of the stream it writes to.
# Example: `invoke-direct {v2, v0}, Ljava/io/ObjectOutputStream;-><init>(Ljava/io/OutputStream;)V`
_OBJECT_STREAM_INIT_RE = re.compile(
    r"^invoke-direct\s+\{(\w+),\s*(\w+)\},\s*Ljava/io/ObjectOutputStream;-><init>\(Ljava/io/OutputStream;\)V"
)

# Matches an if-ge instruction.
# Captures:
#   (1) first register,
#   (2) second register.
# Example: `if-ge v0, v1, :cond_1f`
_IF_GE_RE = re.compile(r"^if-ge\s+(\w+),\s*(\w+),")

# Matches an add-int/lit8 instruction.
# Captures:
#   (1) destination register,
#   (2) source register,
#   (3) literal.
# Example: `add-int/lit8 v0, v0, 0x1`
_ADD_INT_LIT8_RE = re.compile(r"^add-int/lit8\s+(\w+),\s*(\w+),\s*(\S+)")

# Java names of the primitive types, which can never be null.
_PRIMITIVE_TYPES = frozenset(PRIMITIVES.values())

# Matchers whose dest_reg should invalidate pending register tracking.
_CLOBBER_MATCHERS = [match_array_length, match_const]


def _implements_parcelable(lines: list[str]) -> bool:
    """Check whether the file contains an .implements Parcelable directive."""
    return any(
        (impl := match_implements(line)) is not None and impl.interface_path == "android/os/Parcelable"
        for line in lines
    )


@dataclasses.dataclass(frozen=True)
class _GetterCall:
    """A parsed getter call on an object.

    Attributes:
        register: Register of the object the getter is called on, e.g. "p0".
        owner_class: JVM class path of the owner, e.g. "com/example/MyClass".
        method_name: Full method name including 'get' prefix, e.g. "getAppId".
        return_type: JVM return type descriptor, e.g. "I" or "Ljava/lang/String;".
    """

    register: str
    owner_class: str
    method_name: str
    return_type: str


@dataclasses.dataclass(frozen=True)
class ReadFromParcelCall:
    """Parsed readFromParcel call on a p-register.

    Attributes:
        register_num: The p-register index, e.g. 1.
    """

    register_num: int


def _match_getter(line: str) -> _GetterCall | None:
    """Match an invoke-virtual getter call (get* or boolean is* method with no arguments).

    Example: `invoke-virtual {p0}, Lcom/example/MyClass;->getAppId()I`
    Example: `invoke-virtual {p0}, Lcom/example/MyClass;->getName()Ljava/lang/String;`
    Example: `invoke-virtual {p0}, Lcom/example/MyClass;->isDown()Z`
    """
    m = _GETTER_RE.match(line.strip())
    if not m:
        return None
    method_name = m.group(3)
    if method_name.startswith("is") and not (m.group(4) == "Z" and method_name[2:3].isupper()):
        return None
    return _GetterCall(
        register=m.group(1),
        owner_class=m.group(2),
        method_name=m.group(3),
        return_type=m.group(4),
    )


def _next_instruction(lines: list[str], start: int) -> int | None:
    """Return the index of the first instruction at or after start.

    Skips blank lines, labels, comments and directives. Returns None when the
    method ends first.
    """
    for i in range(start, len(lines)):
        stripped = lines[i].strip()
        if stripped == ".end method":
            return None
        if stripped and not stripped.startswith((".", ":", "#")):
            return i
    return None


def _match_element_write(lines: list[str], start: int, value_reg: str) -> tuple[str, str | None, int] | None:
    """Match the Parcel write of a loop element held in value_reg, starting at start.

    The element is written directly, or after one no-argument call on it:
        invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V
    or:
        invoke-virtual {v2}, Ljava/lang/Integer;->intValue()I
        move-result v4
        invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V

    Returns the Parcel method name, the call made on the element if any (e.g.
    "intValue()"), and the index after the write. Returns None if there is no
    such write.
    """
    i = _next_instruction(lines, start)
    if i is None:
        return None
    written_reg = value_reg
    call = None
    unboxing = match_invoke_virtual(lines[i])
    if unboxing is not None and unboxing.registers == [value_reg] and unboxing.arg_descriptor == "":
        call = _format_call(unboxing.method_name, unboxing.arg_descriptor, [], {})
        i = _next_instruction(lines, i + 1)
        if i is None:
            return None
        result = match_move_result(lines[i])
        if result is None:
            return None
        written_reg = result.dest_reg
        i = _next_instruction(lines, i + 1)
        if i is None:
            return None
    write = _PARCEL_WRITE_RE.match(lines[i].strip())
    if write is None:
        return None
    regs = [r.strip() for r in write.group(1).split(",")]
    if len(regs) < 2 or regs[1] != written_reg:
        return None
    return write.group(2), call, i + 1


def _match_cast_type(lines: list[str], start: int, reg: str) -> tuple[str, int]:
    """Read an optional check-cast of reg at start.

    Returns the Java type and the index after the cast, or java.lang.Object
    and start when there is no cast.
    """
    i = _next_instruction(lines, start)
    if i is not None:
        cast = _CHECK_CAST_RE.match(lines[i].strip())
        if cast and cast.group(1) == reg:
            return parse_jvm_type_erased(cast.group(2)), i + 1
    return "java.lang.Object", start


def _match_map_entry_loop(lines: list[str], start: int, map_reg: str) -> tuple[list[ParcelableEntryPart], int] | None:
    """Match a loop that writes every key and value of the map in map_reg.

    The loop must have exactly this shape, starting at start:
        invoke-virtual {v3}, Ljava/util/HashMap;->keySet()Ljava/util/Set;
        move-result-object v4
        invoke-interface {v4}, Ljava/util/Set;->iterator()Ljava/util/Iterator;
        move-result-object v1
        :goto_8c
        invoke-interface {v1}, Ljava/util/Iterator;->hasNext()Z
        move-result v4
        if-eqz v4, :cond_b3
        invoke-interface {v1}, Ljava/util/Iterator;->next()Ljava/lang/Object;
        move-result-object v2
        check-cast v2, Ljava/lang/Integer;
        <write of the key, see _match_element_write>
        invoke-virtual {v3, v2}, Ljava/util/HashMap;->get(Ljava/lang/Object;)Ljava/lang/Object;
        move-result-object v4
        check-cast v4, Ljava/lang/String;
        <write of the value, see _match_element_write>
        goto :goto_8c

    Returns the key and value parts and the index after the loop, or None if
    any step differs.
    """

    def expect_call(i: int | None, matcher, method_name: str, registers: list[str]) -> int | None:
        """Match a call followed by its move-result; return the index of the move-result."""
        i = _next_instruction(lines, i) if i is not None else None
        if i is None:
            return None
        call = matcher(lines[i])
        if call is None or call.method_name != method_name or call.registers != registers:
            return None
        i = _next_instruction(lines, i + 1)
        if i is None or match_move_result(lines[i]) is None:
            return None
        return i

    def result_reg(i: int) -> str:
        move = match_move_result(lines[i])
        assert move is not None
        return move.dest_reg

    i = expect_call(start, match_invoke_virtual, "keySet", [map_reg])
    if i is None:
        return None
    i = expect_call(i + 1, match_invoke_interface, "iterator", [result_reg(i)])
    if i is None:
        return None
    iterator_reg = result_reg(i)

    i = expect_call(i + 1, match_invoke_interface, "hasNext", [iterator_reg])
    if i is None:
        return None
    has_next_reg = result_reg(i)
    i = _next_instruction(lines, i + 1)
    if i is None:
        return None
    exit_test = lines[i].strip()
    zero_test = _IF_ZERO_TEST_RE.match(exit_test)
    if not exit_test.startswith("if-eqz") or zero_test is None or zero_test.group(1) != has_next_reg:
        return None

    i = expect_call(i + 1, match_invoke_interface, "next", [iterator_reg])
    if i is None:
        return None
    key_reg = result_reg(i)
    key_type, after_key_cast = _match_cast_type(lines, i + 1, key_reg)
    key_write = _match_element_write(lines, after_key_cast, key_reg)
    if key_write is None:
        return None
    key_method, key_call, after_key_write = key_write

    i = expect_call(after_key_write, match_invoke_virtual, "get", [map_reg, key_reg])
    if i is None:
        return None
    value_reg = result_reg(i)
    value_type, after_value_cast = _match_cast_type(lines, i + 1, value_reg)
    value_write = _match_element_write(lines, after_value_cast, value_reg)
    if value_write is None:
        return None
    value_method, value_call, after_value_write = value_write

    i = _next_instruction(lines, after_value_write)
    if i is None or not lines[i].strip().startswith("goto"):
        return None

    parts = [
        ParcelableEntryPart(part="key", type=key_type, parcel_method=key_method, writes=key_call),
        ParcelableEntryPart(part="value", type=value_type, parcel_method=value_method, writes=value_call),
    ]
    return parts, i + 1


def _match_list_element_loop(
    lines: list[str],
    start: int,
    list_reg: str,
    count_reg: str,
    field_name: str | None,
) -> tuple[list[ParcelableEntryPart], int] | None:
    """Match a counted loop that writes every element of a list.

    list_reg holds the list and count_reg its size. The list may be loaded
    again from the field named field_name inside the loop. The loop must have
    exactly this shape, starting at start:
        const/4 v0, 0x0
        :goto_f
        if-ge v0, v1, :cond_1f
        iget-object v2, p0, Lcom/example/MyClass;->mSlot:Ljava/util/ArrayList;
        invoke-virtual {v2, v0}, Ljava/util/ArrayList;->get(I)Ljava/lang/Object;
        move-result-object v2
        check-cast v2, Ljava/util/Map;
        <write of the element, see _match_element_write>
        add-int/lit8 v0, v0, 0x1
        goto :goto_f

    Returns the element part and the index after the loop, or None if any
    step differs.
    """
    i = _next_instruction(lines, start)
    if i is None:
        return None
    counter = match_const(lines[i])
    if counter is None or counter.variant is not None or counter.value != "0x0":
        return None
    counter_reg = counter.dest_reg

    i = _next_instruction(lines, i + 1)
    if i is None:
        return None
    exit_test = _IF_GE_RE.match(lines[i].strip())
    if exit_test is None or exit_test.groups() != (counter_reg, count_reg):
        return None

    i = _next_instruction(lines, i + 1)
    if i is None:
        return None
    reload = match_iget(lines[i])
    if reload is not None:
        if reload.source_reg != "p0" or reload.field_name != field_name:
            return None
        list_reg = reload.dest_reg
        i = _next_instruction(lines, i + 1)
        if i is None:
            return None

    get = match_invoke_virtual(lines[i]) or match_invoke_interface(lines[i])
    if get is None or get.method_name != "get" or get.arg_descriptor != "I" or get.registers != [list_reg, counter_reg]:
        return None
    i = _next_instruction(lines, i + 1)
    if i is None:
        return None
    element = match_move_result(lines[i])
    if element is None:
        return None
    element_type, after_cast = _match_cast_type(lines, i + 1, element.dest_reg)
    element_write = _match_element_write(lines, after_cast, element.dest_reg)
    if element_write is None:
        return None
    element_method, element_call, after_write = element_write

    i = _next_instruction(lines, after_write)
    if i is None:
        return None
    increment = _ADD_INT_LIT8_RE.match(lines[i].strip())
    if increment is None or increment.groups() != (counter_reg, counter_reg, "0x1"):
        return None
    i = _next_instruction(lines, i + 1)
    if i is None or not lines[i].strip().startswith("goto"):
        return None

    part = ParcelableEntryPart(part="element", type=element_type, parcel_method=element_method, writes=element_call)
    return [part], i + 1


def _parse_field_getters(lines: list[str]) -> tuple[dict[str, tuple[str, str]], set[str]]:
    """Find the instance methods of a class that only return one of its fields.

    Such a method's whole body is a field load and a return:
        .method public getAppId()I
            iget v0, p0, Lcom/example/MyClass;->mAppId:I
            return v0
        .end method

    Returns a dict mapping each such method's name to the field's name and
    Java type, and the names of all no-argument instance methods the class
    defines (which shadow a superclass's methods of the same name).
    """
    generic_types = parse_field_generic_types(lines)
    getters: dict[str, tuple[str, str]] = {}
    defined: set[str] = set()
    i = 0
    while i < len(lines):
        method = match_method(lines[i])
        descriptor = _NO_ARG_DESCRIPTOR_RE.match(method.descriptor) if method else None
        if method is None or descriptor is None or "static" in method.modifiers:
            i += 1
            continue
        method_name = descriptor.group(1)
        defined.add(method_name)
        body = []
        i += 1
        while i < len(lines) and lines[i].strip() != ".end method":
            stripped = lines[i].strip()
            if stripped and not stripped.startswith((".", ":", "#")):
                body.append(stripped)
            i += 1
        if len(body) != 2:
            continue
        load = match_iget(body[0])
        returned = _RETURN_VALUE_RE.match(body[1])
        if load is None or returned is None or load.source_reg != "p0" or returned.group(1) != load.dest_reg:
            continue
        if load.field_name in generic_types:
            field_type = parse_jvm_type_generic(generic_types[load.field_name])
        else:
            field_type = parse_jvm_type_erased(load.type_descriptor)
        getters[method_name] = (load.field_name, field_type)
    return getters, defined


def _resolve_field_getters(smali_path: str, lines: list[str], jvm_class_path: str) -> dict[str, tuple[str, str]]:
    """Find the field getters callable on a class, including inherited ones.

    Superclasses are read from the same smali tree as smali_path, for as long
    as their files are found there. A method the class defines itself takes
    precedence over a superclass's method of the same name.

    Returns a dict mapping method name to the field's name and Java type.
    """
    getters, defined = _parse_field_getters(lines)
    class_suffix = jvm_class_path + ".smali"
    if not smali_path.endswith(class_suffix):
        return getters
    tree_root = smali_path[: -len(class_suffix)]

    visited = {jvm_class_path}
    while True:
        super_line = find_line(lines, _SUPER_RE)
        super_match = _SUPER_RE.match(lines[super_line].strip()) if super_line is not None else None
        if super_match is None or super_match.group(1) in visited:
            return getters
        super_class = super_match.group(1)
        visited.add(super_class)
        super_path = tree_root + super_class + ".smali"
        if not os.path.isfile(super_path):
            return getters
        lines = read_file_lines(super_path)
        super_getters, super_defined = _parse_field_getters(lines)
        for method_name, field in super_getters.items():
            if method_name not in defined:
                getters[method_name] = field
        defined |= super_defined


def _format_call(method_name: str, arg_descriptor: str, arg_regs: list[str], const_ints: dict[str, int]) -> str:
    """Render a method call for display, e.g. "getTime()" or "substring(0, 40)".

    An argument is shown by value when its register holds a known int constant,
    and by its Java type otherwise.
    """
    arg_types = parse_jvm_type_list_erased(arg_descriptor)
    if len(arg_types) != len(arg_regs):
        # long and double arguments take two registers each; show types only.
        return f"{method_name}({', '.join(arg_types)})"
    args = [str(const_ints[reg]) if reg in const_ints else arg_type for reg, arg_type in zip(arg_regs, arg_types)]
    return f"{method_name}({', '.join(args)})"


@dataclasses.dataclass(frozen=True)
class UnlistedWrite:
    """A Parcel write in writeToParcel that produced no entry.

    Attributes:
        line_index: Index of the write in the file's lines.
        parcel_method: The Parcel.writeXxx method called, e.g. "writeInt".
        reason: Why there is no entry. "null_value": the constant written in
            place of a listed entry when its field is null; that entry's
            null_value records it. "constant": another constant is written, such
            as the other value of a flag. "alternate_branch":
            the other branch of a write that is listed. "unexplained": the
            written value could not be traced to a field or a constant.
    """

    line_index: int
    parcel_method: str
    reason: str


def _parse_write_to_parcel(
    lines: list[str],
    generic_types: dict[str, str],
    field_getters: dict[str, tuple[str, str]],
) -> list[ParcelableEntry]:
    """Parse the writeToParcel method body for serialization entries.

    Entries are returned in serialization order. See _scan_write_to_parcel.
    """
    entries, _ = _scan_write_to_parcel(lines, generic_types, field_getters)
    return entries


def _scan_write_to_parcel(
    lines: list[str],
    generic_types: dict[str, str],
    field_getters: dict[str, tuple[str, str]],
) -> tuple[list[ParcelableEntry], list[UnlistedWrite]]:
    """Parse the writeToParcel method body for serialization entries.

    Args:
        generic_types: Field name to generic JVM type, from parse_field_generic_types.
        field_getters: Method name to the name and Java type of the field that
            method returns, from _resolve_field_getters. A getter found here is
            reported as that field; any other getter is reported under its own
            method name with name_source 'method'.

    Returns the entries, and every Parcel write that produced no entry.

    Uses register-level tracking to correctly pair field loads with Parcel
    writes. This handles three serialization patterns:

    1. iget-based (direct field access):
        # v0 = this.mName
        iget-object v0, p0, Lcom/example/MyClass;->mName:Ljava/lang/String;
        # p1.writeString(v0)
        invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V

    2. getter-based:
        # v0 = this.getName()
        invoke-virtual {p0}, Lcom/example/MyClass;->getName()Ljava/lang/String;
        move-result-object v0
        # p1.writeString(v0)
        invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V

    3. chained-call (method on a field value):
        # v0 = this.mStartTime
        iget-object v0, p0, Lcom/example/MyClass;->mStartTime:Ljava/util/Date;
        # v0 = v0.getTime()
        invoke-virtual {v0}, Ljava/util/Date;->getTime()J
        move-result-wide v0
        # p1.writeLong(v0)
        invoke-virtual {p1, v0, v1}, Landroid/os/Parcel;->writeLong(J)V

    4. boolean written as a 0/1 constant (the field is only tested):
        # v1 = 1
        const/4 v1, 0x1
        # v0 = this.mEnabled
        iget-boolean v0, p0, Lcom/example/MyClass;->mEnabled:Z
        # the branch target sets v1 = 0
        if-eqz v0, :cond_19
        # p1.writeInt(v1)
        invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V

    5. object that serializes itself (the Parcel is passed to the field):
        # v0 = this.mName
        iget-object v0, p0, Lcom/example/MyClass;->mName:Landroid/content/ComponentName;
        # v0.writeToParcel(p1, v2)
        invoke-virtual {v0, p1, v2}, Landroid/content/ComponentName;->writeToParcel(Landroid/os/Parcel;I)V

    6. booleans packed into an array created in the method (one entry, with
       the fields listed in `elements` in index order):
        # v0 = new boolean[2]
        const/4 v1, 0x2
        new-array v0, v1, [Z
        # v0[0] = this.mFirst
        const/4 v1, 0x0
        iget-boolean v2, p0, Lcom/example/MyClass;->mFirst:Z
        aput-boolean v2, v0, v1
        # v0[1] = this.mSecond
        const/4 v1, 0x1
        iget-boolean v2, p0, Lcom/example/MyClass;->mSecond:Z
        aput-boolean v2, v0, v1
        # p1.writeBooleanArray(v0)
        invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V

    7. collection size, optionally followed by a loop over a map's entries or
       a list's elements (one entry with `writes: size`, and the loop's writes
       in `per_entry`; see _match_map_entry_loop and _match_list_element_loop):
        # v3 = this.mParams
        iget-object v3, p0, Lcom/example/MyClass;->mParams:Ljava/util/HashMap;
        # p1.writeInt(v3.size())
        invoke-virtual {v3}, Ljava/util/HashMap;->size()I
        move-result v4
        invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V
        # for each key: p1.writeInt(key); p1.writeString(v3.get(key))
        (see _match_map_entry_loop)

    8. presence flag before a nullable value (one entry with `writes: presence`,
       followed by the value's own entry):
        # v0 = this.mName
        iget-object v0, p0, Lcom/example/MyClass;->mName:Landroid/content/ComponentName;
        # the branch target writes 0
        if-eqz v0, :cond_19
        # p1.writeInt(1)
        const/4 v0, 0x1
        invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V

    9. array length before the array (one entry with `writes: size`, followed
       by the array's own entry):
        # v1 = this.mData
        iget-object v1, p0, Lcom/example/MyClass;->mData:[B
        # p1.writeInt(v1.length)
        array-length v1, v1
        invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V

    10. value serialized with Java serialization and written as bytes (one
        entry with `writes: java_serialized`):
        # v2 = new ObjectOutputStream(v0)
        invoke-direct {v2, v0}, Ljava/io/ObjectOutputStream;-><init>(Ljava/io/OutputStream;)V
        # v2.writeObject(this.mPlayer)
        iget-object v4, p0, Lcom/example/MyClass;->mPlayer:Ljava/lang/Object;
        invoke-virtual {v2, v4}, Ljava/io/ObjectOutputStream;->writeObject(Ljava/lang/Object;)V
        # v3 = v0.toByteArray()
        invoke-virtual {v0}, Ljava/io/ByteArrayOutputStream;->toByteArray()[B
        move-result-object v3
        # p1.writeByteArray(v3)
        invoke-virtual {p1, v3}, Landroid/os/Parcel;->writeByteArray([B)V

    11. constant written in place of a value when the field is null (recorded as
        `null_value` on the entry for the same call on the non-null branch):
        # v1 = this.mData
        iget-object v1, p0, Lcom/example/MyClass;->mData:[B
        if-nez v1, :cond_1d
        # p1.writeInt(-1)
        const/4 v1, -0x1
        invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V
        ...
        :cond_1d
        # p1.writeInt(v1.length)   <- this entry gets null_value: -1
        ...

    12. value written only when the field is not null, with nothing written
        otherwise (the entry gets `written_if: not_null`):
        # v0 = this.mData
        iget-object v0, p0, Lcom/example/MyClass;->mData:Landroid/os/Parcelable;
        if-eqz v0, :cond_22
        # p1.writeParcelable(v0, p2)
        invoke-virtual {p1, v0, p2}, Landroid/os/Parcel;->writeParcelable(Landroid/os/Parcelable;I)V
        :cond_22

    A branch the compiler placed after the method's return and that jumps back
    into the method is the alternative to the code just before the label it
    jumps to. When both write the same entries, the value is written once, so
    the entries from the later block are dropped:
        invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V
        :goto_1d
        ...
        return-void
        :cond_41
        iget-object v0, p0, Lcom/example/MyClass;->mName:Ljava/lang/String;
        invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V
        goto :goto_1d

    For a chained call other than size(), the call is recorded in `writes` as
    it appears in the code, e.g. `writes: getTime()`, with constant arguments
    shown by value. It is not recorded when another path joins between the call
    and the write, or when the other branch writes the value without the call.

    Entries are returned in serialization order.
    """
    entries: list[ParcelableEntry] = []
    # Line index of the write behind each entry, parallel to entries.
    entry_lines: list[int] = []
    unlisted: list[UnlistedWrite] = []

    # Move to the first writeToParcel method line
    method_line = find_line(lines, _METHOD_WRITE_TO_PARCEL_RE)
    if method_line is None:
        return entries, unlisted

    # Start scanning the method body (line after the declaration)
    i = method_line + 1

    # Values to track a register.
    # We need a field value to be loaded into a register AND actually used in a Parcel.writeXxx call.
    # If something clobbers that register before the write happens, reset this tracking state.
    pending: tuple[str, str, str] | None = None  # (name, resolved_type, name_source)
    pending_reg: str | None = None
    pending_is_boolean: bool = False
    # True once a conditional branch has tested the pending boolean's register.
    pending_is_tested: bool = False
    awaiting_move_result: tuple[str, str, str] | None = None  # from getter or chained call
    # Number of entries emitted before each label seen so far.
    entries_at_label: dict[str, int] = {}
    # True once the method's first return or throw has been passed.
    is_after_return = False
    # Number of entries emitted before the current straight-line block began.
    block_start = 0
    # What the pending or awaited value is, when it is derived from the field
    # by something other than a chained call (e.g. "java_serialized").
    pending_writes: str | None = None
    awaiting_writes: str | None = None
    # The call made on the field whose result is the pending or awaited value,
    # as written in the code (e.g. "getTime()"). Not set for size().
    pending_call: str | None = None
    awaiting_call: str | None = None
    # ObjectOutputStream registers, mapped to the register of the stream each writes to.
    object_streams: dict[str, str] = {}
    # Byte stream registers, mapped to the one value serialized into each so far.
    # None once a stream has received more than one value.
    serialized_streams: dict[str, tuple[str, str, str] | None] = {}
    # Register of the collection whose size() result is pending or awaited.
    size_receiver: str | None = None
    # Registers currently holding a known wide (long) constant, and its value.
    wide_consts: dict[str, int] = {}
    # Labels reached when a field is null, mapped to that field's name.
    null_branch_labels: dict[str, str] = {}
    # Name of the field that is known to be null on the path being read.
    null_path_field: str | None = None
    # Labels reached only when a field is not null, mapped to that field's name.
    nonnull_branch_labels: dict[str, str] = {}
    # Name of the field that is known not to be null on the path being read.
    nonnull_path_field: str | None = None
    # Entries emitted on a path taken only when their field is not null.
    nonnull_only_entries: list[ParcelableEntry] = []
    # Fields for which an entry was also emitted on their null path.
    fields_written_when_null: set[str] = set()

    def note_emitted(entry: ParcelableEntry) -> None:
        """Record on which side of a null test of its field the entry was emitted."""
        if entry.name is None:
            return
        if entry.name == nonnull_path_field:
            nonnull_only_entries.append(entry)
        if entry.name == null_path_field:
            fields_written_when_null.add(entry.name)

    # Null constants written before the entry they stand in for was emitted:
    # field name -> (Parcel method, constant, index of the write in unlisted).
    deferred_null_values: dict[str, tuple[str, int, int]] = {}
    # Registers currently holding a known int constant, and its value.
    const_ints: dict[str, int] = {}
    # boolean[] arrays created in this method, by register: the field stored at
    # each index so far. An array is dropped once it can no longer be accounted for.
    inline_arrays: dict[str, list[str | None]] = {}

    while i < len(lines):
        stripped = lines[i].strip()

        # We've reached the end of the method, bail
        if stripped == ".end method":
            break

        if stripped.startswith(":"):
            entries_at_label[stripped] = len(entries)
            # Another path may join here with a different value in the register.
            pending_call = None
            null_path_field = null_branch_labels.get(stripped)
            nonnull_path_field = nonnull_branch_labels.get(stripped)
            i += 1
            continue

        if stripped.startswith(("return", "throw")):
            is_after_return = True
            block_start = len(entries)
            null_path_field = None
            nonnull_path_field = None
            i += 1
            continue

        # goto ends a block. A block after the return that repeats the entries
        # emitted just before its target label is the other branch of the same writes.
        if stripped.startswith("goto"):
            block = entries[block_start:]
            rejoin = entries_at_label.get(stripped.split()[-1])
            if is_after_return and block and rejoin is not None and len(block) <= rejoin <= block_start:
                inline = entries[rejoin - len(block) : rejoin]
                # The same write on both branches, whatever call each applies to the value.
                if [dataclasses.replace(e, writes=None) for e in inline] == [
                    dataclasses.replace(e, writes=None) for e in block
                ]:
                    for kept, dropped in zip(inline, block):
                        if kept.writes != dropped.writes:
                            kept.writes = None
                    unlisted.extend(
                        UnlistedWrite(line_index=line, parcel_method=entry.parcel_method, reason="alternate_branch")
                        for entry, line in zip(block, entry_lines[block_start:])
                    )
                    del entries[block_start:]
                    del entry_lines[block_start:]
            block_start = len(entries)
            null_path_field = None
            nonnull_path_field = None
            i += 1
            continue

        # Parse iget-based (direct field access)
        iget = match_iget(stripped)
        if iget:
            # If we have a generic type associated with that field name, parse the generic type
            if iget.field_name in generic_types:
                resolved_type = parse_jvm_type_generic(generic_types[iget.field_name])
            # Otherwise, it's not generic, parse the erased type
            else:
                resolved_type = parse_jvm_type_erased(iget.type_descriptor)

            # Consider this field as "pending" and track its register.
            # If something clobbers this register before we see a Parcel.writeXxx that uses it,
            # invalidate the pending state.
            pending = (iget.field_name, resolved_type, "field")
            pending_reg = iget.dest_reg
            pending_is_boolean = iget.variant == "boolean"
            pending_is_tested = False
            size_receiver = None
            pending_writes = None
            pending_call = None
            awaiting_writes = None
            awaiting_call = None
            awaiting_move_result = None
            const_ints.pop(iget.dest_reg, None)
            inline_arrays.pop(iget.dest_reg, None)
            wide_consts.pop(iget.dest_reg, None)
            i += 1
            continue

        # Parse getter-based (only on this/p0)
        getter = _match_getter(stripped)
        if getter and getter.register == "p0":
            # A getter that only returns a field is that field. Any other getter
            # is reported under its own name.
            # At this point, the next line we want looks like:
            # - `move-result v0` or
            # - `move-result-object v1`
            # where the destination register can be anything (v0, v1, etc.)
            returned_field = field_getters.get(getter.method_name)
            if returned_field is not None:
                awaiting_move_result = (returned_field[0], returned_field[1], "field")
            else:
                awaiting_move_result = (getter.method_name, parse_jvm_type_erased(getter.return_type), "method")
            size_receiver = None
            pending_writes = None
            pending_call = None
            awaiting_writes = None
            awaiting_call = None
            pending = None
            pending_reg = None
            pending_is_boolean = False
            pending_is_tested = False
            i += 1
            continue

        # Conditional branch on the pending value. A boolean is being converted
        # to 0/1 and a nullable value is being checked for null; either way the
        # next write may use a constant's register.
        zero_test = _IF_ZERO_TEST_RE.match(stripped)
        if (
            zero_test
            and pending is not None
            and zero_test.group(1) == pending_reg
            and (pending_is_boolean or pending[1] not in _PRIMITIVE_TYPES)
        ):
            pending_is_tested = True
            if not pending_is_boolean and pending[0] is not None:
                # if-eqz jumps away when the value is null; if-nez falls through when it is.
                if stripped.startswith("if-eqz"):
                    null_branch_labels[stripped.split()[-1]] = pending[0]
                    nonnull_path_field = pending[0]
                else:
                    null_path_field = pending[0]
                    nonnull_branch_labels[stripped.split()[-1]] = pending[0]
            i += 1
            continue

        # array-length of the pending array: its length is now the pending value.
        array_length = match_array_length(stripped)
        if array_length is not None and pending is not None and array_length.source_reg == pending_reg:
            size_receiver = array_length.source_reg
            pending_reg = array_length.dest_reg
            pending_is_boolean = False
            pending_is_tested = False
            const_ints.pop(array_length.dest_reg, None)
            inline_arrays.pop(array_length.dest_reg, None)
            wide_consts.pop(array_length.dest_reg, None)
            i += 1
            continue

        # new-array of booleans with a known size: start tracking its elements.
        new_array = _NEW_ARRAY_RE.match(stripped)
        if new_array:
            array_reg, size_reg, array_type = new_array.groups()
            size = const_ints.get(size_reg)
            const_ints.pop(array_reg, None)
            inline_arrays.pop(array_reg, None)
            wide_consts.pop(array_reg, None)
            if array_type == "[Z" and size is not None and size > 0:
                inline_arrays[array_reg] = [None] * size
            if array_reg == pending_reg:
                pending = None
                pending_reg = None
                pending_is_boolean = False
                pending_is_tested = False
            i += 1
            continue

        # aput-boolean into a tracked array: record the pending boolean field at
        # that index. Any other store means the array's contents are not known.
        aput = _APUT_BOOLEAN_RE.match(stripped)
        if aput:
            value_reg, array_reg, index_reg = aput.groups()
            elements = inline_arrays.get(array_reg)
            if elements is not None:
                index = const_ints.get(index_reg)
                is_pending_field = (
                    pending is not None and pending_is_boolean and pending[2] == "field" and value_reg == pending_reg
                )
                if pending is not None and is_pending_field and index is not None and 0 <= index < len(elements):
                    elements[index] = pending[0]
                else:
                    del inline_arrays[array_reg]
            if value_reg == pending_reg:
                pending = None
                pending_reg = None
                pending_is_boolean = False
                pending_is_tested = False
            i += 1
            continue

        # Parcel.writeXxx - consumes the pending entry if the written register
        # is the pending one, or holds 0/1 after the pending boolean was tested.
        # A tracked array whose every index is filled yields one entry.
        # Checked before move-result and chained calls so that a direct
        # iget -> writeXxx pair is consumed immediately.
        write_match = _PARCEL_WRITE_RE.match(stripped)
        if write_match:
            regs = [r.strip() for r in write_match.group(1).split(",")]
            method_name = write_match.group(2)
            data_reg = regs[1] if len(regs) >= 2 else None

            # A constant in the written register is the field's value only for a
            # boolean, where it is the 0/1 the field was converted to.
            holds_constant = data_reg is not None and data_reg in const_ints
            is_pending_value = data_reg == pending_reg and (pending_is_boolean or not holds_constant)
            is_pending_as_constant = pending_is_tested and data_reg is not None and const_ints.get(data_reg) in (0, 1)
            entries_before = len(entries)
            after_loop_line: int | None = None
            constant = const_ints.get(data_reg) if data_reg in const_ints else wide_consts.get(data_reg)
            inline_elements = inline_arrays.pop(data_reg, None) if data_reg is not None else None
            if inline_elements is not None and method_name == "writeBooleanArray":
                filled = [name for name in inline_elements if name is not None]
                if len(filled) == len(inline_elements):
                    entries.append(
                        ParcelableEntry(
                            name=None,
                            name_source="inline_array",
                            type="boolean[]",
                            parcel_method=method_name,
                            elements=filled,
                        )
                    )
            elif pending is not None and pending_reg is not None and (is_pending_value or is_pending_as_constant):
                entry = ParcelableEntry(
                    name=pending[0],
                    name_source=pending[2],
                    type=pending[1],
                    parcel_method=method_name,
                )
                entries.append(entry)
                if is_pending_as_constant and not pending_is_boolean:
                    entry.writes = "presence"
                elif pending_writes is not None and is_pending_value:
                    entry.writes = pending_writes
                elif pending_call is not None and is_pending_value:
                    entry.writes = pending_call
                elif size_receiver is not None and is_pending_value:
                    entry.writes = "size"
                    loop = _match_map_entry_loop(lines, i + 1, size_receiver)
                    if loop is None and data_reg is not None:
                        loop = _match_list_element_loop(lines, i + 1, size_receiver, data_reg, pending[0])
                    if loop is not None:
                        entry.per_entry, after_loop = loop
                        # Resume at the line after the loop; the += 1 below is undone here.
                        after_loop_line = after_loop - 1

            if len(entries) > entries_before:
                entry_lines.append(i)
                note_emitted(entries[-1])
                # A null constant written earlier for this field stands in for this entry.
                new_entry = entries[-1]
                deferred = deferred_null_values.get(new_entry.name) if new_entry.name is not None else None
                if deferred is not None and deferred[0] == new_entry.parcel_method and new_entry.writes != "presence":
                    new_entry.null_value = deferred[1]
                    unlisted[deferred[2]] = dataclasses.replace(unlisted[deferred[2]], reason="null_value")
                    del deferred_null_values[new_entry.name]
            elif method_name.startswith("write"):
                reason = "unexplained" if constant is None else "constant"
                if constant is not None and null_path_field is not None:
                    # The constant is what this call writes when the field is null. It
                    # belongs to the field's entry for the same call on the other branch.
                    stood_in_for = next(
                        (
                            e
                            for e in entries
                            if e.name == null_path_field
                            and e.parcel_method == method_name
                            and e.writes != "presence"
                            and e.null_value is None
                        ),
                        None,
                    )
                    if stood_in_for is not None:
                        stood_in_for.null_value = constant
                        reason = "null_value"
                    else:
                        deferred_null_values[null_path_field] = (method_name, constant, len(unlisted))
                unlisted.append(UnlistedWrite(line_index=i, parcel_method=method_name, reason=reason))
            null_path_field = None
            if after_loop_line is not None:
                i = after_loop_line

            pending = None
            pending_reg = None
            pending_is_boolean = False
            pending_is_tested = False
            size_receiver = None
            pending_writes = None
            pending_call = None
            awaiting_writes = None
            awaiting_call = None
            awaiting_move_result = None
            i += 1
            continue

        # new ObjectOutputStream(stream): remember which stream it writes to.
        stream_init = _OBJECT_STREAM_INIT_RE.match(stripped)
        if stream_init:
            object_streams[stream_init.group(1)] = stream_init.group(2)
            i += 1
            continue

        stream_call = match_invoke_virtual(stripped)

        # <ObjectOutputStream>.writeObject(<pending>): the pending value is
        # serialized into the underlying stream.
        if (
            stream_call is not None
            and stream_call.owner_class == "java/io/ObjectOutputStream"
            and stream_call.method_name == "writeObject"
            and len(stream_call.registers) == 2
            and stream_call.registers[0] in object_streams
        ):
            byte_stream = object_streams[stream_call.registers[0]]
            is_first_value = byte_stream not in serialized_streams
            if is_first_value and pending is not None and stream_call.registers[1] == pending_reg:
                serialized_streams[byte_stream] = (pending[0], pending[1], pending[2])
            else:
                serialized_streams[byte_stream] = None
            pending = None
            pending_reg = None
            pending_is_boolean = False
            pending_is_tested = False
            i += 1
            continue

        # <ByteArrayOutputStream>.toByteArray(): the result is the one value
        # serialized into that stream.
        if (
            stream_call is not None
            and stream_call.owner_class == "java/io/ByteArrayOutputStream"
            and stream_call.method_name == "toByteArray"
            and len(stream_call.registers) == 1
            and serialized_streams.get(stream_call.registers[0]) is not None
        ):
            awaiting_move_result = serialized_streams[stream_call.registers[0]]
            awaiting_writes = "java_serialized"
            awaiting_call = None
            size_receiver = None
            pending = None
            pending_reg = None
            pending_is_boolean = False
            pending_is_tested = False
            i += 1
            continue

        # <pending>.writeToParcel(parcel, flags) - the pending object serializes itself.
        # Checked before chained calls, which would otherwise wait for a move-result.
        self_write = match_invoke_virtual(stripped) or match_invoke_interface(stripped)
        if (
            self_write is not None
            and self_write.method_name == "writeToParcel"
            and self_write.arg_descriptor == "Landroid/os/Parcel;I"
            and pending is not None
            and self_write.registers[0] == pending_reg
        ):
            entries.append(
                ParcelableEntry(
                    name=pending[0],
                    name_source=pending[2],
                    type=pending[1],
                    parcel_method="writeToParcel",
                )
            )
            entry_lines.append(i)
            note_emitted(entries[-1])
            pending = None
            pending_reg = None
            pending_is_boolean = False
            pending_is_tested = False
            awaiting_move_result = None
            i += 1
            continue

        # Chained call: invoke-virtual on the pending register (e.g. mStartTime.getTime()).
        # The return value is still derived from the pending field, so preserve
        # the field name through the upcoming move-result.
        if stripped.startswith("invoke-virtual") and pending is not None and pending_reg is not None:
            reg_match = re.search(r"\{(\w+)", stripped)
            if reg_match and reg_match.group(1) == pending_reg:
                awaiting_move_result = (pending[0], pending[1], pending[2])
                previous_call = pending_call
                pending_writes = None
                pending_call = None
                awaiting_writes = None
                awaiting_call = None
                chained = match_invoke_virtual(stripped)
                is_size_call = (
                    chained is not None
                    and chained.method_name == "size"
                    and chained.arg_descriptor == ""
                    and chained.return_descriptor == "I"
                )
                size_receiver = pending_reg if is_size_call else None
                if chained is not None and not is_size_call:
                    call = _format_call(chained.method_name, chained.arg_descriptor, chained.registers[1:], const_ints)
                    awaiting_call = call if previous_call is None else f"{previous_call}.{call}"
                pending = None
                pending_reg = None
                pending_is_boolean = False
                pending_is_tested = False
                i += 1
                continue

        # Boxing of the pending primitive (e.g. Boolean.valueOf(v1)): the boxed
        # object is still the pending value, so keep it through the move-result.
        boxing = _BOXING_RE.match(stripped)
        if boxing and pending is not None and boxing.group(1) == pending_reg:
            awaiting_move_result = (pending[0], pending[1], pending[2])
            awaiting_writes = pending_writes
            awaiting_call = pending_call
            size_receiver = None
            pending = None
            pending_reg = None
            pending_is_boolean = False
            pending_is_tested = False
            i += 1
            continue

        # move-result: stores the return value of a previous invoke
        move = match_move_result(stripped)
        if move:
            const_ints.pop(move.dest_reg, None)
            inline_arrays.pop(move.dest_reg, None)
            wide_consts.pop(move.dest_reg, None)
            pending_is_tested = False
            if awaiting_move_result is not None:
                pending = awaiting_move_result
                pending_reg = move.dest_reg
                pending_writes = awaiting_writes
                pending_call = awaiting_call
                # A boolean returned by a call is converted to 0/1 like a boolean field.
                pending_is_boolean = pending[1] == "boolean"
                awaiting_move_result = None
                awaiting_writes = None
                awaiting_call = None
            elif pending_reg is not None and move.dest_reg == pending_reg:
                # Something else wrote to our pending register, invalidate
                pending = None
                pending_reg = None
            i += 1
            continue

        # Instructions that clobber a register: invalidate pending if they
        # overwrite the register we're tracking. Exceptions: iget-boolean
        # followed by const/4 is the standard boolean-to-int conversion
        # pattern (writeInt(val ? 1 : 0)), and a null-tested value followed by
        # const/4 is its presence flag, so we preserve pending.
        for matcher in _CLOBBER_MATCHERS:
            result = matcher(stripped)
            if result is not None:
                const_ints.pop(result.dest_reg, None)
                inline_arrays.pop(result.dest_reg, None)
                wide_consts.pop(result.dest_reg, None)
                if isinstance(result, SmaliConstInstruction) and result.variant == "wide":
                    try:
                        wide_consts[result.dest_reg] = int(result.value.rstrip("L"), 0)
                    except ValueError:
                        pass
                if isinstance(result, SmaliConstInstruction) and result.variant is None:
                    try:
                        const_ints[result.dest_reg] = int(result.value, 0)
                    except ValueError:
                        pass
                if pending_reg is not None and result.dest_reg == pending_reg:
                    if not (pending_is_boolean or pending_is_tested):
                        pending = None
                        pending_reg = None
                break

        i += 1

    # An entry emitted only on its field's non-null path is conditional. Say so
    # unless a presence flag, a null value or a write on the null path already does.
    for entry in nonnull_only_entries:
        is_marked = entry.name in fields_written_when_null or any(
            other.name == entry.name and (other.writes == "presence" or other.null_value is not None)
            for other in entries
        )
        if not is_marked and any(entry is listed for listed in entries):
            entry.written_if = "not_null"

    return entries, unlisted


def parse_parcelable_file(smali_path: str) -> Parcelable | None:
    """Parse a single .smali file into a Parcelable, if it is one.

    Returns None if the class does not implement Parcelable or has no
    writeToParcel method.
    """
    lines = read_file_lines(smali_path)

    if not _implements_parcelable(lines):
        return None

    class_directive = parse_class_directive(lines)
    if class_directive is None:
        logger.warning("could not parse class directive from: %s", smali_path)
        return None

    generic_types = parse_field_generic_types(lines)
    field_getters = _resolve_field_getters(smali_path, lines, class_directive.jvm_class_path)
    entries = _parse_write_to_parcel(lines, generic_types, field_getters)

    return Parcelable(
        class_name=class_directive.class_name,
        package=class_directive.package,
        full_jvm_class=class_directive.jvm_class_path,
        serialization=entries,
        source_file=smali_path,
    )
