from dataclasses import dataclass, field


@dataclass
class ParcelableEntryPart:
    """One Parcel write made for every element of a collection."""

    part: str
    """Which part of the element this is: 'key' or 'value' of a map entry, or
    'element' for a list element as a whole."""

    type: str
    """Java type name of that part (e.g. 'java.lang.Integer')."""

    write_method: str
    """The method called to write that part, with the same meaning as
    ParcelableEntry.write_method."""

    writes: str | None = None
    """What this write carries when it is not the part itself, with the same
    meaning as ParcelableEntry.writes: the call made on the part whose result
    is written, e.g. 'intValue()'. None when the part itself is written."""


@dataclass
class ParcelableEntry:
    """A single entry in a Parcelable's writeToParcel serialization sequence."""

    name: str | None
    """Identifier of what is written, exactly as it appears in the class: a
    field name, or the name of the method whose result is written. None for an
    array created inside writeToParcel, which has no name of its own."""

    name_source: str
    """What kind of identifier name is: 'field' (a field of the class, read
    directly or through a getter that only returns it), 'method' (a method of
    the class whose result is written and that could not be tied to a field),
    or 'inline_array' (an array created inside writeToParcel and filled from
    fields)."""

    type: str
    """Java type name (e.g. 'String', 'int', 'ArrayList<Foo>')."""

    write_method: str
    """The method called to perform this write: a Parcel method called with the
    value (e.g. 'writeString', 'writeInt'), or 'writeToParcel' when the value's
    own writeToParcel is called with the Parcel."""

    elements: list[str] | None = None
    """For an 'inline_array' entry, the field stored at each array index, in index order."""

    writes: str | None = None
    """What this write carries when it is not the value itself. One of: 'size'
    (the array's or collection's element count); 'presence' (a 1/0 flag saying
    whether the value follows); 'java_serialized' (the value in Java
    serialization form, ObjectOutputStream); or the call made on the value whose
    result is written, as it appears in the code, e.g. 'getTime()' or 'name()'.
    None when the value itself is written."""

    null_value: int | None = None
    """The constant written by this call in place of the value when the field is
    null. Nothing else is written for the field in that case."""

    written_if: str | None = None
    """Condition under which this write happens at all, when nothing else on the
    wire says so: 'not_null' when the write is skipped for a null field and no
    flag, size or null_value marks that. None when the write always happens or
    is already marked."""

    per_entry: list[ParcelableEntryPart] | None = None
    """For a 'size' entry followed by a loop over the collection, the writes
    made for each element, in order."""


@dataclass
class Parcelable:
    """A parsed Parcelable class."""

    class_name: str
    """Simple class name (e.g. 'WifiRegisterDeviceData')."""

    package: str
    """Dotted package name (e.g. 'com.mitsubishielectric.ada.framework.vehicledbmanager')."""

    full_jvm_class: str
    """Full JVM class path (e.g. 'com/mitsubishielectric/ada/framework/vehicledbmanager/WifiRegisterDeviceData')."""

    serialization: list[ParcelableEntry] = field(default_factory=list)
    """Entries in serialization order (as they appear in writeToParcel)."""

    source_file: str | None = None
    """Path to the .smali file this was parsed from."""
