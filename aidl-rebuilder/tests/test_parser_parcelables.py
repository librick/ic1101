from models_parcelable import ParcelableEntry, ParcelableEntryPart
from pathlib import Path

from parser_parcelables import (
    UnlistedWrite,
    _format_call,
    _parse_field_getters,
    _parse_write_to_parcel,
    _resolve_field_getters,
    _scan_write_to_parcel,
    parse_parcelable_file,
)


def _write_to_parcel(body: list[str]) -> list[str]:
    return [".method public writeToParcel(Landroid/os/Parcel;I)V", *body, ".end method"]


def test_parse_write_to_parcel_field_written_directly():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mName", name_source="field", type="java.lang.String", parcel_method="writeString"),
    ]


def test_parse_write_to_parcel_object_field_writes_itself():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "const/4 v2, 0x0",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Landroid/content/ComponentName;",
            "if-eqz v0, :cond_38",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Landroid/content/ComponentName;",
            "invoke-virtual {v0, p1, v2}, Landroid/content/ComponentName;->writeToParcel(Landroid/os/Parcel;I)V",
            ":goto_1a",
            "iget v0, p0, Lcom/example/Foo;->mCode:I",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_38",
            "invoke-virtual {p1, v2}, Landroid/os/Parcel;->writeInt(I)V",
            "goto :goto_1a",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mName",
            name_source="field",
            type="android.content.ComponentName",
            parcel_method="writeInt",
            writes="presence",
        ),
        ParcelableEntry(
            name="mName", name_source="field", type="android.content.ComponentName", parcel_method="writeToParcel"
        ),
        ParcelableEntry(name="mCode", name_source="field", type="int", parcel_method="writeInt"),
    ]


def test_parse_write_to_parcel_interface_typed_field_writes_itself():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mChild:Landroid/os/Parcelable;",
            "invoke-interface {v0, p1, p2}, Landroid/os/Parcelable;->writeToParcel(Landroid/os/Parcel;I)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mChild", name_source="field", type="android.os.Parcelable", parcel_method="writeToParcel"
        ),
    ]


def test_parse_write_to_parcel_getter_result_writes_itself():
    lines = _write_to_parcel(
        [
            "invoke-virtual {p0}, Lcom/example/Foo;->getIdentity()Lcom/example/Identity;",
            "move-result-object v0",
            "invoke-virtual {v0, p1, p2}, Lcom/example/Identity;->writeToParcel(Landroid/os/Parcel;I)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="getIdentity", name_source="method", type="com.example.Identity", parcel_method="writeToParcel"
        ),
    ]


def test_parse_write_to_parcel_self_write_of_other_register_is_not_an_entry():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mName:Landroid/content/ComponentName;",
            "invoke-virtual {v3, p1, p2}, Lcom/example/Other;->writeToParcel(Landroid/os/Parcel;I)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_chained_call_keeps_field_name():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mStartTime:Ljava/util/Date;",
            "invoke-virtual {v0}, Ljava/util/Date;->getTime()J",
            "move-result-wide v0",
            "invoke-virtual {p1, v0, v1}, Landroid/os/Parcel;->writeLong(J)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mStartTime", name_source="field", type="java.util.Date", parcel_method="writeLong", writes="getTime()"
        ),
    ]


def test_parse_write_to_parcel_boolean_copied_into_field_register():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "const/4 v2, 0x0",
            "iget-boolean v0, p0, Lcom/example/Foo;->mFirst:Z",
            "if-eqz v0, :cond_17",
            "move v0, v1",
            ":goto_c",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_17",
            "move v0, v2",
            "goto :goto_c",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mFirst", name_source="field", type="boolean", parcel_method="writeInt"),
    ]


def test_parse_write_to_parcel_boolean_written_from_constant_register():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "const/4 v2, 0x0",
            "iget-boolean v0, p0, Lcom/example/Foo;->mFirst:Z",
            "if-eqz v0, :cond_17",
            "move v0, v1",
            ":goto_c",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-boolean v0, p0, Lcom/example/Foo;->mSecond:Z",
            "if-eqz v0, :cond_19",
            ":goto_13",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_17",
            "move v0, v2",
            "goto :goto_c",
            ":cond_19",
            "move v1, v2",
            "goto :goto_13",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mFirst", name_source="field", type="boolean", parcel_method="writeInt"),
        ParcelableEntry(name="mSecond", name_source="field", type="boolean", parcel_method="writeInt"),
    ]


def test_parse_write_to_parcel_boolean_written_in_each_branch():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "const/4 v2, 0x0",
            "iget-boolean v0, p0, Lcom/example/Foo;->mFlag:Z",
            "if-nez v0, :cond_25",
            "invoke-virtual {p1, v2}, Landroid/os/Parcel;->writeInt(I)V",
            ":goto_18",
            "return-void",
            ":cond_25",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "goto :goto_18",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mFlag", name_source="field", type="boolean", parcel_method="writeInt"),
    ]


def test_parse_write_to_parcel_tested_boolean_skips_non_constant_write():
    lines = _write_to_parcel(
        [
            "const/16 v1, 0x10",
            "iget-boolean v0, p0, Lcom/example/Foo;->mFlag:Z",
            "if-eqz v0, :cond_9",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":cond_9",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_presence_flag_from_constant_register():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "const/4 v2, 0x0",
            "iget-object v0, p0, Lcom/example/Foo;->mChild:Lcom/example/Bar;",
            "if-eqz v0, :cond_34",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v0, p0, Lcom/example/Foo;->mChild:Lcom/example/Bar;",
            "invoke-virtual {v0, p1, v2}, Lcom/example/Bar;->writeToParcel(Landroid/os/Parcel;I)V",
            ":goto_e",
            "return-void",
            ":cond_34",
            "invoke-virtual {p1, v2}, Landroid/os/Parcel;->writeInt(I)V",
            "goto :goto_e",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mChild", name_source="field", type="com.example.Bar", parcel_method="writeInt", writes="presence"
        ),
        ParcelableEntry(name="mChild", name_source="field", type="com.example.Bar", parcel_method="writeToParcel"),
    ]


def test_parse_write_to_parcel_presence_flag_from_constant_in_field_register():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x0",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "if-eqz v0, :cond_19",
            "const/4 v0, 0x1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            ":goto_13",
            "return-void",
            ":cond_19",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "goto :goto_13",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mName", name_source="field", type="java.lang.String", parcel_method="writeInt", writes="presence"
        ),
        ParcelableEntry(name="mName", name_source="field", type="java.lang.String", parcel_method="writeString"),
    ]


def test_parse_write_to_parcel_presence_flag_when_null_branch_comes_first():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "const/4 v2, 0x0",
            "iget-object v0, p0, Lcom/example/Foo;->mChild:Lcom/example/Bar;",
            "if-nez v0, :cond_c",
            "invoke-virtual {p1, v2}, Landroid/os/Parcel;->writeInt(I)V",
            ":goto_b",
            "return-void",
            ":cond_c",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v0, p0, Lcom/example/Foo;->mChild:Lcom/example/Bar;",
            "invoke-virtual {v0, p1, v2}, Lcom/example/Bar;->writeToParcel(Landroid/os/Parcel;I)V",
            "goto :goto_b",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mChild", name_source="field", type="com.example.Bar", parcel_method="writeInt", writes="presence"
        ),
        ParcelableEntry(name="mChild", name_source="field", type="com.example.Bar", parcel_method="writeToParcel"),
    ]


def test_parse_write_to_parcel_value_written_only_when_not_null():
    lines = _write_to_parcel(
        [
            "iget v0, p0, Lcom/example/Foo;->mCount:I",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v0, p0, Lcom/example/Foo;->mData:Landroid/os/Parcelable;",
            "if-eqz v0, :cond_22",
            "iget-object v0, p0, Lcom/example/Foo;->mData:Landroid/os/Parcelable;",
            "invoke-virtual {p1, v0, p2}, Landroid/os/Parcel;->writeParcelable(Landroid/os/Parcelable;I)V",
            ":cond_22",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        _COUNT_ENTRY,
        ParcelableEntry(
            name="mData",
            name_source="field",
            type="android.os.Parcelable",
            parcel_method="writeParcelable",
            written_if="not_null",
        ),
        ParcelableEntry(name="mName", name_source="field", type="java.lang.String", parcel_method="writeString"),
    ]


def test_parse_write_to_parcel_value_written_after_branches_rejoin_is_unconditional():
    lines = _write_to_parcel(
        [
            "const/16 v3, 0x28",
            "iget-object v1, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "if-eqz v1, :cond_2d",
            "iget-object v1, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "const/4 v2, 0x0",
            "invoke-virtual {v1, v2, v3}, Ljava/lang/String;->substring(II)Ljava/lang/String;",
            "move-result-object v0",
            ":goto_1a",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "return-void",
            ":cond_2d",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "goto :goto_1a",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mName", name_source="field", type="java.lang.String", parcel_method="writeString"),
    ]


def test_parse_write_to_parcel_null_tested_value_with_other_constant_is_not_an_entry():
    lines = _write_to_parcel(
        [
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "if-nez v1, :cond_9",
            "const/4 v1, -0x1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":cond_9",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_array_length_before_array():
    lines = _write_to_parcel(
        [
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "if-nez v1, :cond_18",
            "const/4 v1, -0x1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":goto_12",
            "return-void",
            ":cond_18",
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "array-length v1, v1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeByteArray([B)V",
            "goto :goto_12",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mData", name_source="field", type="byte[]", parcel_method="writeInt", writes="size", null_value=-1
        ),
        ParcelableEntry(name="mData", name_source="field", type="byte[]", parcel_method="writeByteArray"),
    ]


def test_parse_write_to_parcel_array_length_into_other_register():
    lines = _write_to_parcel(
        [
            "iget-object v1, p0, Lcom/example/Foo;->mItems:[Lcom/example/Item;",
            "array-length v0, v1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mItems", name_source="field", type="com.example.Item[]", parcel_method="writeInt", writes="size"
        ),
    ]


def test_parse_write_to_parcel_guard_boolean_yields_only_guarded_field():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "iget-boolean v0, p0, Lcom/example/Foo;->mHasCount:Z",
            "if-eqz v0, :cond_b",
            "iget v0, p0, Lcom/example/Foo;->mCount:I",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            ":cond_b",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mCount", name_source="field", type="int", parcel_method="writeInt"),
    ]


def test_parse_write_to_parcel_inline_boolean_array():
    lines = _write_to_parcel(
        [
            "iget v1, p0, Lcom/example/Foo;->mLayerType:I",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "const/4 v1, 0x2",
            "new-array v0, v1, [Z",
            "const/4 v1, 0x0",
            "iget-boolean v2, p0, Lcom/example/Foo;->mFullScreenFlag:Z",
            "aput-boolean v2, v0, v1",
            "const/4 v1, 0x1",
            "iget-boolean v2, p0, Lcom/example/Foo;->mTransparentFlag:Z",
            "aput-boolean v2, v0, v1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mLayerType", name_source="field", type="int", parcel_method="writeInt"),
        ParcelableEntry(
            name=None,
            name_source="inline_array",
            type="boolean[]",
            parcel_method="writeBooleanArray",
            elements=["mFullScreenFlag", "mTransparentFlag"],
        ),
    ]


def test_parse_write_to_parcel_inline_boolean_array_size_register_reused_for_array():
    lines = _write_to_parcel(
        [
            "const/4 v0, 0x2",
            "new-array v0, v0, [Z",
            "const/4 v1, 0x0",
            "iget-boolean v2, p0, Lcom/example/Foo;->mFirst:Z",
            "aput-boolean v2, v0, v1",
            "const/4 v1, 0x1",
            "iget-boolean v2, p0, Lcom/example/Foo;->mSecond:Z",
            "aput-boolean v2, v0, v1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name=None,
            name_source="inline_array",
            type="boolean[]",
            parcel_method="writeBooleanArray",
            elements=["mFirst", "mSecond"],
        ),
    ]


def test_parse_write_to_parcel_inline_boolean_array_written_after_other_fields():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "new-array v0, v1, [Z",
            "const/4 v1, 0x0",
            "iget-boolean v2, p0, Lcom/example/Foo;->mNotify:Z",
            "aput-boolean v2, v0, v1",
            "iget v1, p0, Lcom/example/Foo;->mTiming:I",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mTiming", name_source="field", type="int", parcel_method="writeInt"),
        ParcelableEntry(
            name=None,
            name_source="inline_array",
            type="boolean[]",
            parcel_method="writeBooleanArray",
            elements=["mNotify"],
        ),
    ]


def test_parse_write_to_parcel_boolean_array_field_is_a_plain_entry():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mLocation:[Z",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mLocation", name_source="field", type="boolean[]", parcel_method="writeBooleanArray"),
    ]


def test_parse_write_to_parcel_inline_boolean_array_with_unfilled_index_is_not_an_entry():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x2",
            "new-array v0, v1, [Z",
            "const/4 v1, 0x0",
            "iget-boolean v2, p0, Lcom/example/Foo;->mFirst:Z",
            "aput-boolean v2, v0, v1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_inline_boolean_array_with_non_field_element_is_not_an_entry():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x2",
            "new-array v0, v1, [Z",
            "const/4 v1, 0x0",
            "iget-boolean v2, p0, Lcom/example/Foo;->mFirst:Z",
            "aput-boolean v2, v0, v1",
            "const/4 v1, 0x1",
            "aput-boolean v3, v0, v1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_inline_boolean_array_with_unknown_size_is_not_an_entry():
    lines = _write_to_parcel(
        [
            "new-array v0, v5, [Z",
            "const/4 v1, 0x0",
            "iget-boolean v2, p0, Lcom/example/Foo;->mFirst:Z",
            "aput-boolean v2, v0, v1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeBooleanArray([Z)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


_MAP_HEAD = [
    "iget-object v3, p0, Lcom/example/Foo;->mParams:Ljava/util/HashMap;",
    "if-eqz v3, :cond_af",
    "invoke-virtual {v3}, Ljava/util/HashMap;->size()I",
    "move-result v4",
    "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V",
]

_MAP_TAIL = [
    ":cond_af",
    "const/4 v4, -0x1",
    "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V",
    ":cond_b3",
    "iget v4, p0, Lcom/example/Foo;->mCount:I",
    "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V",
    "return-void",
]

_MAP_GENERICS = {"mParams": "Ljava/util/HashMap<Ljava/lang/Integer;Ljava/lang/String;>;"}
_MAP_TYPE = "java.util.HashMap<java.lang.Integer, java.lang.String>"
_COUNT_ENTRY = ParcelableEntry(name="mCount", name_source="field", type="int", parcel_method="writeInt")


def test_parse_write_to_parcel_map_written_entry_by_entry():
    lines = _write_to_parcel(
        [
            *_MAP_HEAD,
            "invoke-virtual {v3}, Ljava/util/HashMap;->keySet()Ljava/util/Set;",
            "move-result-object v4",
            "invoke-interface {v4}, Ljava/util/Set;->iterator()Ljava/util/Iterator;",
            "move-result-object v1",
            '.local v1, "i$":Ljava/util/Iterator;',
            ":goto_8c",
            "invoke-interface {v1}, Ljava/util/Iterator;->hasNext()Z",
            "move-result v4",
            "if-eqz v4, :cond_b3",
            "invoke-interface {v1}, Ljava/util/Iterator;->next()Ljava/lang/Object;",
            "move-result-object v2",
            "check-cast v2, Ljava/lang/Integer;",
            '.local v2, "key":Ljava/lang/Integer;',
            "invoke-virtual {v2}, Ljava/lang/Integer;->intValue()I",
            "move-result v4",
            "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V",
            "invoke-virtual {v3, v2}, Ljava/util/HashMap;->get(Ljava/lang/Object;)Ljava/lang/Object;",
            "move-result-object v4",
            "check-cast v4, Ljava/lang/String;",
            "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "goto :goto_8c",
            *_MAP_TAIL,
        ]
    )
    assert _parse_write_to_parcel(lines, _MAP_GENERICS, {}) == [
        ParcelableEntry(
            name="mParams",
            name_source="field",
            type=_MAP_TYPE,
            parcel_method="writeInt",
            writes="size",
            null_value=-1,
            per_entry=[
                ParcelableEntryPart(
                    part="key", type="java.lang.Integer", parcel_method="writeInt", writes="intValue()"
                ),
                ParcelableEntryPart(part="value", type="java.lang.String", parcel_method="writeString"),
            ],
        ),
        _COUNT_ENTRY,
    ]


def test_parse_write_to_parcel_map_with_key_written_directly():
    lines = _write_to_parcel(
        [
            *_MAP_HEAD,
            "invoke-virtual {v3}, Ljava/util/HashMap;->keySet()Ljava/util/Set;",
            "move-result-object v4",
            "invoke-interface {v4}, Ljava/util/Set;->iterator()Ljava/util/Iterator;",
            "move-result-object v1",
            ":goto_8c",
            "invoke-interface {v1}, Ljava/util/Iterator;->hasNext()Z",
            "move-result v4",
            "if-eqz v4, :cond_b3",
            "invoke-interface {v1}, Ljava/util/Iterator;->next()Ljava/lang/Object;",
            "move-result-object v2",
            "check-cast v2, Ljava/lang/String;",
            "invoke-virtual {p1, v2}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "invoke-virtual {v3, v2}, Ljava/util/HashMap;->get(Ljava/lang/Object;)Ljava/lang/Object;",
            "move-result-object v4",
            "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeValue(Ljava/lang/Object;)V",
            "goto :goto_8c",
            *_MAP_TAIL,
        ]
    )
    entries = _parse_write_to_parcel(lines, {}, {})
    assert entries[0].writes == "size"
    assert entries[0].per_entry == [
        ParcelableEntryPart(part="key", type="java.lang.String", parcel_method="writeString"),
        ParcelableEntryPart(part="value", type="java.lang.Object", parcel_method="writeValue"),
    ]
    assert entries[1:] == [_COUNT_ENTRY]


def test_parse_write_to_parcel_collection_size_without_loop():
    lines = _write_to_parcel([*_MAP_HEAD, *_MAP_TAIL])
    assert _parse_write_to_parcel(lines, _MAP_GENERICS, {}) == [
        ParcelableEntry(
            name="mParams", name_source="field", type=_MAP_TYPE, parcel_method="writeInt", writes="size", null_value=-1
        ),
        _COUNT_ENTRY,
    ]


def test_parse_write_to_parcel_map_loop_of_other_shape_has_no_per_entry():
    lines = _write_to_parcel(
        [
            *_MAP_HEAD,
            "invoke-virtual {v3}, Ljava/util/HashMap;->keySet()Ljava/util/Set;",
            "move-result-object v4",
            "invoke-interface {v4}, Ljava/util/Set;->iterator()Ljava/util/Iterator;",
            "move-result-object v1",
            ":goto_8c",
            "invoke-interface {v1}, Ljava/util/Iterator;->hasNext()Z",
            "move-result v4",
            "if-eqz v4, :cond_b3",
            "invoke-interface {v1}, Ljava/util/Iterator;->next()Ljava/lang/Object;",
            "move-result-object v2",
            "check-cast v2, Ljava/lang/Integer;",
            "invoke-static {v2}, Lcom/example/Util;->encode(Ljava/lang/Integer;)I",
            "move-result v4",
            "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V",
            "goto :goto_8c",
            *_MAP_TAIL,
        ]
    )
    assert _parse_write_to_parcel(lines, _MAP_GENERICS, {}) == [
        ParcelableEntry(
            name="mParams", name_source="field", type=_MAP_TYPE, parcel_method="writeInt", writes="size", null_value=-1
        ),
        _COUNT_ENTRY,
    ]


def test_parse_write_to_parcel_field_written_in_either_branch_is_one_entry():
    lines = _write_to_parcel(
        [
            "const/16 v2, 0x28",
            "iget-object v0, p0, Lcom/example/Foo;->mId:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "if-eqz v0, :cond_41",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "invoke-virtual {v0}, Ljava/lang/String;->length()I",
            "move-result v0",
            "if-le v0, v2, :cond_41",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "const/4 v1, 0x0",
            "invoke-virtual {v0, v1, v2}, Ljava/lang/String;->substring(II)Ljava/lang/String;",
            "move-result-object v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            ":goto_1d",
            "iget v0, p0, Lcom/example/Foo;->mCount:I",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_41",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "goto :goto_1d",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mId", name_source="field", type="java.lang.String", parcel_method="writeString"),
        ParcelableEntry(name="mName", name_source="field", type="java.lang.String", parcel_method="writeString"),
        _COUNT_ENTRY,
    ]


def test_parse_write_to_parcel_block_after_return_with_other_entries_is_kept():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "if-eqz v0, :cond_c",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            ":goto_7",
            "iget v0, p0, Lcom/example/Foo;->mCount:I",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_c",
            "iget-object v0, p0, Lcom/example/Foo;->mFallback:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "goto :goto_7",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mName",
            name_source="field",
            type="java.lang.String",
            parcel_method="writeString",
            written_if="not_null",
        ),
        _COUNT_ENTRY,
        ParcelableEntry(name="mFallback", name_source="field", type="java.lang.String", parcel_method="writeString"),
    ]


def test_parse_write_to_parcel_main_path_after_return_is_kept():
    lines = _write_to_parcel(
        [
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "if-nez v1, :cond_9",
            "const/4 v1, -0x1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":goto_8",
            "return-void",
            ":cond_9",
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeByteArray([B)V",
            "goto :goto_8",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mData", name_source="field", type="byte[]", parcel_method="writeByteArray", written_if="not_null"
        ),
    ]


_LIST_HEAD = [
    "iget-object v2, p0, Lcom/example/Foo;->mSlot:Ljava/util/ArrayList;",
    "invoke-virtual {v2}, Ljava/util/ArrayList;->size()I",
    "move-result v1",
    '.local v1, "num":I',
    "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
    "const/4 v0, 0x0",
    '.local v0, "i":I',
    ":goto_f",
    "if-ge v0, v1, :cond_1f",
]

_LIST_TAIL = [
    "add-int/lit8 v0, v0, 0x1",
    "goto :goto_f",
    ":cond_1f",
    "iget v0, p0, Lcom/example/Foo;->mCount:I",
    "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
    "return-void",
]

_LIST_GENERICS = {"mSlot": "Ljava/util/ArrayList<Ljava/util/HashMap<Ljava/lang/String;Ljava/lang/String;>;>;"}
_LIST_TYPE = "java.util.ArrayList<java.util.HashMap<java.lang.String, java.lang.String>>"


def test_parse_write_to_parcel_list_written_element_by_element():
    lines = _write_to_parcel(
        [
            *_LIST_HEAD,
            "iget-object v2, p0, Lcom/example/Foo;->mSlot:Ljava/util/ArrayList;",
            "invoke-virtual {v2, v0}, Ljava/util/ArrayList;->get(I)Ljava/lang/Object;",
            "move-result-object v2",
            "check-cast v2, Ljava/util/Map;",
            "invoke-virtual {p1, v2}, Landroid/os/Parcel;->writeMap(Ljava/util/Map;)V",
            *_LIST_TAIL,
        ]
    )
    assert _parse_write_to_parcel(lines, _LIST_GENERICS, {}) == [
        ParcelableEntry(
            name="mSlot",
            name_source="field",
            type=_LIST_TYPE,
            parcel_method="writeInt",
            writes="size",
            per_entry=[ParcelableEntryPart(part="element", type="java.util.Map", parcel_method="writeMap")],
        ),
        _COUNT_ENTRY,
    ]


def test_parse_write_to_parcel_list_loop_without_reload_and_with_unboxing():
    lines = _write_to_parcel(
        [
            *_LIST_HEAD,
            "invoke-interface {v2, v0}, Ljava/util/List;->get(I)Ljava/lang/Object;",
            "move-result-object v3",
            "check-cast v3, Ljava/lang/Integer;",
            "invoke-virtual {v3}, Ljava/lang/Integer;->intValue()I",
            "move-result v4",
            "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V",
            *_LIST_TAIL,
        ]
    )
    entries = _parse_write_to_parcel(lines, {}, {})
    assert entries[0].writes == "size"
    assert entries[0].per_entry == [
        ParcelableEntryPart(part="element", type="java.lang.Integer", parcel_method="writeInt", writes="intValue()"),
    ]
    assert entries[1:] == [_COUNT_ENTRY]


def test_parse_write_to_parcel_list_loop_reloading_another_field_has_no_per_entry():
    lines = _write_to_parcel(
        [
            *_LIST_HEAD,
            "iget-object v2, p0, Lcom/example/Foo;->mOther:Ljava/util/ArrayList;",
            "invoke-virtual {v2, v0}, Ljava/util/ArrayList;->get(I)Ljava/lang/Object;",
            "move-result-object v2",
            "check-cast v2, Ljava/util/Map;",
            "invoke-virtual {p1, v2}, Landroid/os/Parcel;->writeMap(Ljava/util/Map;)V",
            *_LIST_TAIL,
        ]
    )
    entries = _parse_write_to_parcel(lines, _LIST_GENERICS, {})
    assert entries[0] == ParcelableEntry(
        name="mSlot", name_source="field", type=_LIST_TYPE, parcel_method="writeInt", writes="size"
    )


_STREAMS = [
    "new-instance v0, Ljava/io/ByteArrayOutputStream;",
    "invoke-direct {v0}, Ljava/io/ByteArrayOutputStream;-><init>()V",
    "const/4 v1, 0x0",
    "const/4 v3, 0x0",
    ":try_start_7",
    "new-instance v2, Ljava/io/ObjectOutputStream;",
    "invoke-direct {v2, v0}, Ljava/io/ObjectOutputStream;-><init>(Ljava/io/OutputStream;)V",
]

_STREAM_RESULT_WRITTEN = [
    "invoke-virtual {v0}, Ljava/io/ByteArrayOutputStream;->toByteArray()[B",
    ":try_end_14",
    ".catch Ljava/io/IOException; {:try_start_7 .. :try_end_14} :catch_30",
    "move-result-object v3",
    "if-eqz v2, :cond_1a",
    "invoke-virtual {v2}, Ljava/io/ObjectOutputStream;->close()V",
    ":cond_1a",
    "if-eqz v0, :cond_1f",
    "invoke-virtual {v0}, Ljava/io/ByteArrayOutputStream;->close()V",
    ":cond_1f",
    "move-object v1, v2",
    ":goto_20",
    "invoke-virtual {p1, v3}, Landroid/os/Parcel;->writeByteArray([B)V",
    "return-void",
    ":catch_30",
    "move-exception v4",
    "goto :goto_20",
]


def test_parse_write_to_parcel_field_written_as_java_serialized_bytes():
    lines = _write_to_parcel(
        [
            *_STREAMS,
            "iget-object v4, p0, Lcom/example/Foo;->mPlayer:Ljava/lang/Object;",
            "invoke-virtual {v2, v4}, Ljava/io/ObjectOutputStream;->writeObject(Ljava/lang/Object;)V",
            *_STREAM_RESULT_WRITTEN,
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mPlayer",
            name_source="field",
            type="java.lang.Object",
            parcel_method="writeByteArray",
            writes="java_serialized",
        ),
    ]


def test_parse_write_to_parcel_stream_with_two_values_is_not_an_entry():
    lines = _write_to_parcel(
        [
            *_STREAMS,
            "iget-object v4, p0, Lcom/example/Foo;->mPlayer:Ljava/lang/Object;",
            "invoke-virtual {v2, v4}, Ljava/io/ObjectOutputStream;->writeObject(Ljava/lang/Object;)V",
            "iget-object v4, p0, Lcom/example/Foo;->mOther:Ljava/lang/Object;",
            "invoke-virtual {v2, v4}, Ljava/io/ObjectOutputStream;->writeObject(Ljava/lang/Object;)V",
            *_STREAM_RESULT_WRITTEN,
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_stream_with_non_field_value_is_not_an_entry():
    lines = _write_to_parcel(
        [
            *_STREAMS,
            "invoke-virtual {v2, v5}, Ljava/io/ObjectOutputStream;->writeObject(Ljava/lang/Object;)V",
            *_STREAM_RESULT_WRITTEN,
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_bytes_of_unrelated_stream_are_not_an_entry():
    lines = _write_to_parcel(
        [
            *_STREAMS,
            "iget-object v4, p0, Lcom/example/Foo;->mPlayer:Ljava/lang/Object;",
            "invoke-virtual {v2, v4}, Ljava/io/ObjectOutputStream;->writeObject(Ljava/lang/Object;)V",
            "invoke-virtual {v6}, Ljava/io/ByteArrayOutputStream;->toByteArray()[B",
            "move-result-object v3",
            "invoke-virtual {p1, v3}, Landroid/os/Parcel;->writeByteArray([B)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_boolean_getter_boxed_for_write_value():
    lines = _write_to_parcel(
        [
            "invoke-virtual {p0}, Lcom/example/Foo;->getAppId()I",
            "move-result v1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "invoke-virtual {p0}, Lcom/example/Foo;->isDown()Z",
            "move-result v1",
            "invoke-static {v1}, Ljava/lang/Boolean;->valueOf(Z)Ljava/lang/Boolean;",
            "move-result-object v1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeValue(Ljava/lang/Object;)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="getAppId", name_source="method", type="int", parcel_method="writeInt"),
        ParcelableEntry(name="isDown", name_source="method", type="boolean", parcel_method="writeValue"),
    ]


def test_parse_write_to_parcel_boxed_long_field():
    lines = _write_to_parcel(
        [
            "iget-wide v2, p0, Lcom/example/Foo;->mTime:J",
            "invoke-static {v2, v3}, Ljava/lang/Long;->valueOf(J)Ljava/lang/Long;",
            "move-result-object v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeValue(Ljava/lang/Object;)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="mTime", name_source="field", type="long", parcel_method="writeValue"),
    ]


def test_parse_write_to_parcel_boolean_getter_written_as_int():
    lines = _write_to_parcel(
        [
            "invoke-virtual {p0}, Lcom/example/Foo;->isEnabled()Z",
            "move-result v0",
            "if-eqz v0, :cond_c",
            "const/4 v0, 0x1",
            ":goto_8",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_c",
            "const/4 v0, 0x0",
            "goto :goto_8",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(name="isEnabled", name_source="method", type="boolean", parcel_method="writeInt"),
    ]


def test_parse_write_to_parcel_is_method_that_is_not_a_boolean_getter_is_ignored():
    lines = _write_to_parcel(
        [
            "invoke-virtual {p0}, Lcom/example/Foo;->issue()I",
            "move-result v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "invoke-virtual {p0}, Lcom/example/Foo;->isCount()I",
            "move-result v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_parse_write_to_parcel_boxing_of_other_register_is_not_an_entry():
    lines = _write_to_parcel(
        [
            "iget v1, p0, Lcom/example/Foo;->mCount:I",
            "invoke-static {v5}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;",
            "move-result-object v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeValue(Ljava/lang/Object;)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == []


def test_scan_write_to_parcel_reports_constant_write():
    lines = _write_to_parcel(
        [
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "if-nez v1, :cond_9",
            "const/4 v1, -0x1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":cond_9",
            "const-wide/16 v2, -0x1",
            "invoke-virtual {p1, v2, v3}, Landroid/os/Parcel;->writeLong(J)V",
            "return-void",
        ]
    )
    entries, unlisted = _scan_write_to_parcel(lines, {}, {})
    assert entries == []
    assert unlisted == [
        UnlistedWrite(line_index=4, parcel_method="writeInt", reason="constant"),
        UnlistedWrite(line_index=7, parcel_method="writeLong", reason="constant"),
    ]


def test_scan_write_to_parcel_reports_alternate_branch():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "if-eqz v0, :cond_c",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            ":goto_7",
            "iget v0, p0, Lcom/example/Foo;->mCount:I",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_c",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "goto :goto_7",
        ]
    )
    entries, unlisted = _scan_write_to_parcel(lines, {}, {})
    assert [entry.name for entry in entries] == ["mName", "mCount"]
    assert unlisted == [UnlistedWrite(line_index=10, parcel_method="writeString", reason="alternate_branch")]


def test_scan_write_to_parcel_reports_unexplained_write():
    lines = _write_to_parcel(
        [
            "invoke-static {}, Lcom/example/Clock;->now()I",
            "move-result v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "iget v0, p0, Lcom/example/Foo;->mCount:I",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
        ]
    )
    entries, unlisted = _scan_write_to_parcel(lines, {}, {})
    assert entries == [_COUNT_ENTRY]
    assert unlisted == [UnlistedWrite(line_index=3, parcel_method="writeInt", reason="unexplained")]


def test_parse_write_to_parcel_null_constant_in_later_block_sets_null_value():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mDate:Ljava/util/Date;",
            "if-eqz v0, :cond_a9",
            "invoke-virtual {v0}, Ljava/util/Date;->getTime()J",
            "move-result-wide v4",
            "invoke-virtual {p1, v4, v5}, Landroid/os/Parcel;->writeLong(J)V",
            ":goto_5b",
            "iget v4, p0, Lcom/example/Foo;->mCount:I",
            "invoke-virtual {p1, v4}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
            ":cond_a9",
            "const-wide/16 v4, -0x1",
            "invoke-virtual {p1, v4, v5}, Landroid/os/Parcel;->writeLong(J)V",
            "goto :goto_5b",
        ]
    )
    entries, unlisted = _scan_write_to_parcel(lines, {}, {})
    assert entries == [
        ParcelableEntry(
            name="mDate",
            name_source="field",
            type="java.util.Date",
            parcel_method="writeLong",
            writes="getTime()",
            null_value=-1,
        ),
        _COUNT_ENTRY,
    ]
    assert unlisted == [UnlistedWrite(line_index=12, parcel_method="writeLong", reason="null_value")]


def test_parse_write_to_parcel_null_constant_before_entry_sets_null_value():
    lines = _write_to_parcel(
        [
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "if-nez v1, :cond_1d",
            "const/4 v1, -0x1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":goto_17",
            "return-void",
            ":cond_1d",
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "array-length v1, v1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeByteArray([B)V",
            "goto :goto_17",
        ]
    )
    entries, unlisted = _scan_write_to_parcel(lines, {}, {})
    assert entries == [
        ParcelableEntry(
            name="mData", name_source="field", type="byte[]", parcel_method="writeInt", writes="size", null_value=-1
        ),
        ParcelableEntry(name="mData", name_source="field", type="byte[]", parcel_method="writeByteArray"),
    ]
    assert unlisted == [UnlistedWrite(line_index=4, parcel_method="writeInt", reason="null_value")]


def test_parse_write_to_parcel_presence_flag_zero_is_not_a_null_value():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x0",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "if-eqz v0, :cond_19",
            "const/4 v0, 0x1",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            ":goto_13",
            "return-void",
            ":cond_19",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "goto :goto_13",
        ]
    )
    entries, unlisted = _scan_write_to_parcel(lines, {}, {})
    assert [entry.null_value for entry in entries] == [None, None]
    assert unlisted == [UnlistedWrite(line_index=11, parcel_method="writeInt", reason="constant")]


def test_parse_write_to_parcel_null_constant_with_no_matching_entry_stays_constant():
    lines = _write_to_parcel(
        [
            "iget-object v1, p0, Lcom/example/Foo;->mData:[B",
            "if-nez v1, :cond_9",
            "const/4 v1, -0x1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":cond_9",
            "return-void",
        ]
    )
    entries, unlisted = _scan_write_to_parcel(lines, {}, {})
    assert entries == []
    assert unlisted == [UnlistedWrite(line_index=4, parcel_method="writeInt", reason="constant")]


_GETTER_CLASS = [
    ".class public Lcom/example/Foo;",
    ".super Lcom/example/Base;",
    ".implements Landroid/os/Parcelable;",
    ".field private mAppId:I",
    ".field private mIsDown:Z",
    ".field private mItems:Ljava/util/ArrayList;",
    "    .annotation system Ldalvik/annotation/Signature;",
    "        value = {",
    '            "Ljava/util/ArrayList<",',
    '            "Ljava/lang/String;",',
    '            ">;"',
    "        }",
    "    .end annotation",
    ".end field",
    ".method public getAppId()I",
    "    .registers 2",
    "    .prologue",
    "    .line 10",
    "    iget v0, p0, Lcom/example/Foo;->mAppId:I",
    "    return v0",
    ".end method",
    ".method public isDown()Z",
    "    iget-boolean v0, p0, Lcom/example/Foo;->mIsDown:Z",
    "    return v0",
    ".end method",
    ".method public getItems()Ljava/util/ArrayList;",
    "    iget-object v0, p0, Lcom/example/Foo;->mItems:Ljava/util/ArrayList;",
    "    return-object v0",
    ".end method",
    ".method public getTotal()I",
    "    iget v0, p0, Lcom/example/Foo;->mAppId:I",
    "    add-int/lit8 v0, v0, 0x1",
    "    return v0",
    ".end method",
    ".method public static getDefault()I",
    "    const/4 v0, 0x0",
    "    return v0",
    ".end method",
    ".method public setAppId(I)V",
    "    iput p1, p0, Lcom/example/Foo;->mAppId:I",
    "    return-void",
    ".end method",
]


def test_parse_field_getters():
    getters, defined = _parse_field_getters(_GETTER_CLASS)
    assert getters == {
        "getAppId": ("mAppId", "int"),
        "isDown": ("mIsDown", "boolean"),
        "getItems": ("mItems", "java.util.ArrayList<java.lang.String>"),
    }
    assert defined == {"getAppId", "isDown", "getItems", "getTotal"}


def test_parse_write_to_parcel_getter_returning_field_is_that_field():
    lines = _write_to_parcel(
        [
            "invoke-virtual {p0}, Lcom/example/Foo;->getAppId()I",
            "move-result v1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "invoke-virtual {p0}, Lcom/example/Foo;->isDown()Z",
            "move-result v1",
            "invoke-static {v1}, Ljava/lang/Boolean;->valueOf(Z)Ljava/lang/Boolean;",
            "move-result-object v1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeValue(Ljava/lang/Object;)V",
            "invoke-virtual {p0}, Lcom/example/Foo;->getTotal()I",
            "move-result v1",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
        ]
    )
    getters, _ = _parse_field_getters(_GETTER_CLASS)
    assert _parse_write_to_parcel(lines, {}, getters) == [
        ParcelableEntry(name="mAppId", name_source="field", type="int", parcel_method="writeInt"),
        ParcelableEntry(name="mIsDown", name_source="field", type="boolean", parcel_method="writeValue"),
        ParcelableEntry(name="getTotal", name_source="method", type="int", parcel_method="writeInt"),
    ]


def _write_class(root: Path, jvm_class_path: str, lines: list[str]) -> str:
    path = root / (jvm_class_path + ".smali")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return str(path)


_BASE_CLASS = [
    ".class public Lcom/example/Base;",
    ".super Ljava/lang/Object;",
    ".field private mListId:I",
    ".field private mAppId:I",
    ".method public getListId()I",
    "    iget v0, p0, Lcom/example/Base;->mListId:I",
    "    return v0",
    ".end method",
    ".method public getAppId()I",
    "    iget v0, p0, Lcom/example/Base;->mAppId:I",
    "    return v0",
    ".end method",
]

_CHILD_CLASS = [
    ".class public Lcom/example/Child;",
    ".super Lcom/example/Base;",
    ".implements Landroid/os/Parcelable;",
    ".field private mPosition:I",
    ".method public getPosition()I",
    "    iget v0, p0, Lcom/example/Child;->mPosition:I",
    "    return v0",
    ".end method",
    ".method public getAppId()I",
    "    invoke-super {p0}, Lcom/example/Base;->getAppId()I",
    "    move-result v0",
    "    add-int/lit8 v0, v0, 0x1",
    "    return v0",
    ".end method",
    ".method public writeToParcel(Landroid/os/Parcel;I)V",
    "    invoke-virtual {p0}, Lcom/example/Child;->getAppId()I",
    "    move-result v1",
    "    invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
    "    invoke-virtual {p0}, Lcom/example/Child;->getListId()I",
    "    move-result v1",
    "    invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
    "    invoke-virtual {p0}, Lcom/example/Child;->getPosition()I",
    "    move-result v1",
    "    invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
    "    return-void",
    ".end method",
]


def test_resolve_field_getters_includes_inherited_and_respects_overrides(tmp_path: Path):
    _write_class(tmp_path, "com/example/Base", _BASE_CLASS)
    child_path = _write_class(tmp_path, "com/example/Child", _CHILD_CLASS)
    assert _resolve_field_getters(child_path, _CHILD_CLASS, "com/example/Child") == {
        "getPosition": ("mPosition", "int"),
        "getListId": ("mListId", "int"),
    }


def test_resolve_field_getters_without_superclass_file(tmp_path: Path):
    child_path = _write_class(tmp_path, "com/example/Child", _CHILD_CLASS)
    assert _resolve_field_getters(child_path, _CHILD_CLASS, "com/example/Child") == {
        "getPosition": ("mPosition", "int"),
    }


def test_parse_parcelable_file_names_getter_entries_after_fields(tmp_path: Path):
    _write_class(tmp_path, "com/example/Base", _BASE_CLASS)
    child_path = _write_class(tmp_path, "com/example/Child", _CHILD_CLASS)
    parcelable = parse_parcelable_file(child_path)
    assert parcelable is not None
    assert parcelable.serialization == [
        ParcelableEntry(name="getAppId", name_source="method", type="int", parcel_method="writeInt"),
        ParcelableEntry(name="mListId", name_source="field", type="int", parcel_method="writeInt"),
        ParcelableEntry(name="mPosition", name_source="field", type="int", parcel_method="writeInt"),
    ]


def test_format_call_without_arguments():
    assert _format_call("getTime", "", [], {}) == "getTime()"


def test_format_call_shows_constant_arguments_by_value():
    assert _format_call("substring", "II", ["v1", "v2"], {"v1": 0, "v2": 40}) == "substring(0, 40)"


def test_format_call_shows_other_arguments_by_type():
    assert _format_call("format", "Ljava/lang/String;I", ["v1", "v2"], {"v2": 3}) == "format(java.lang.String, 3)"


def test_format_call_with_wide_argument_shows_types():
    assert _format_call("plus", "JI", ["v1", "v2", "v3"], {"v3": 1}) == "plus(long, int)"


def test_parse_write_to_parcel_enum_written_by_name():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->type:Lcom/example/Foo$Kind;",
            "invoke-virtual {v0}, Lcom/example/Foo$Kind;->name()Ljava/lang/String;",
            "move-result-object v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="type", name_source="field", type="com.example.Foo$Kind", parcel_method="writeString", writes="name()"
        ),
    ]


def test_parse_write_to_parcel_call_with_constant_arguments():
    lines = _write_to_parcel(
        [
            "const/16 v2, 0x28",
            "iget-object v0, p0, Lcom/example/Foo;->mName:Ljava/lang/String;",
            "const/4 v1, 0x0",
            "invoke-virtual {v0, v1, v2}, Ljava/lang/String;->substring(II)Ljava/lang/String;",
            "move-result-object v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mName",
            name_source="field",
            type="java.lang.String",
            parcel_method="writeString",
            writes="substring(0, 40)",
        ),
    ]


def test_parse_write_to_parcel_two_chained_calls():
    lines = _write_to_parcel(
        [
            "iget-object v0, p0, Lcom/example/Foo;->mOwner:Lcom/example/Owner;",
            "invoke-virtual {v0}, Lcom/example/Owner;->getId()Ljava/lang/Integer;",
            "move-result-object v0",
            "invoke-virtual {v0}, Ljava/lang/Integer;->intValue()I",
            "move-result v0",
            "invoke-virtual {p1, v0}, Landroid/os/Parcel;->writeInt(I)V",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}, {}) == [
        ParcelableEntry(
            name="mOwner",
            name_source="field",
            type="com.example.Owner",
            parcel_method="writeInt",
            writes="getId().intValue()",
        ),
    ]
