import io

import yaml

from models_parcelable import Parcelable, ParcelableEntry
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
