import io

import yaml

from models_parcelable import Parcelable, ParcelableEntry, ParcelableEntryPart
from writers.parcelable_writer_yaml import ParcelableWriterYaml


def _write(entries: list[ParcelableEntry]) -> list[dict]:
    parcelable = Parcelable(
        class_name="Foo",
        package="com.example",
        full_jvm_class="com/example/Foo",
        serialization=entries,
        source_file="/smali/root/com/example/Foo.smali",
    )
    stream = io.StringIO()
    ParcelableWriterYaml(stream).write([parcelable], ["/smali/root"])
    return yaml.safe_load(stream.getvalue())[0]["serialization"]


def test_write_plain_entry_has_no_elements_key():
    entries = [ParcelableEntry(name="mCount", name_source="field", type="int", parcel_method="writeInt")]
    assert _write(entries) == [
        {"name": "mCount", "name_source": "field", "type": "int", "parcel_method": "writeInt"},
    ]


def test_write_inline_array_entry_lists_elements():
    entries = [
        ParcelableEntry(
            name=None,
            name_source="inline_array",
            type="boolean[]",
            parcel_method="writeBooleanArray",
            elements=["mFirst", "mSecond"],
        )
    ]
    assert _write(entries) == [
        {
            "name": None,
            "name_source": "inline_array",
            "type": "boolean[]",
            "parcel_method": "writeBooleanArray",
            "elements": ["mFirst", "mSecond"],
        },
    ]


def test_write_size_entry_lists_per_entry_writes():
    entries = [
        ParcelableEntry(
            name="mParams",
            name_source="field",
            type="java.util.HashMap<java.lang.Integer, java.lang.String>",
            parcel_method="writeInt",
            writes="size",
            per_entry=[
                ParcelableEntryPart(writes="key", type="java.lang.Integer", parcel_method="writeInt"),
                ParcelableEntryPart(writes="value", type="java.lang.String", parcel_method="writeString"),
            ],
        )
    ]
    assert _write(entries) == [
        {
            "name": "mParams",
            "name_source": "field",
            "type": "java.util.HashMap<java.lang.Integer, java.lang.String>",
            "parcel_method": "writeInt",
            "writes": "size",
            "per_entry": [
                {"writes": "key", "type": "java.lang.Integer", "parcel_method": "writeInt"},
                {"writes": "value", "type": "java.lang.String", "parcel_method": "writeString"},
            ],
        },
    ]


def test_write_entry_with_null_value():
    entries = [
        ParcelableEntry(
            name="mData", name_source="field", type="byte[]", parcel_method="writeInt", writes="size", null_value=-1
        )
    ]
    assert _write(entries) == [
        {
            "name": "mData",
            "name_source": "field",
            "type": "byte[]",
            "parcel_method": "writeInt",
            "writes": "size",
            "null_value": -1,
        },
    ]


def test_write_entry_with_written_if():
    entries = [
        ParcelableEntry(
            name="mData",
            name_source="field",
            type="android.os.Parcelable",
            parcel_method="writeParcelable",
            written_if="not_null",
        )
    ]
    assert _write(entries) == [
        {
            "name": "mData",
            "name_source": "field",
            "type": "android.os.Parcelable",
            "parcel_method": "writeParcelable",
            "written_if": "not_null",
        },
    ]


def test_write_parcelable_is_identified_by_its_fully_qualified_name():
    parcelable = Parcelable(
        class_name="Outer$Inner",
        package="com.example",
        full_jvm_class="com/example/Outer$Inner",
        serialization=[],
        source_file="/smali/root/com/example/Outer$Inner.smali",
    )
    stream = io.StringIO()
    ParcelableWriterYaml(stream).write([parcelable], ["/smali/root"])
    assert yaml.safe_load(stream.getvalue()) == [
        {
            "name": "com.example.Outer$Inner",
            "source_file": "root/com/example/Outer$Inner.smali",
            "serialization": [],
        }
    ]
