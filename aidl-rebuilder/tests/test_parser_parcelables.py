from models_parcelable import ParcelableEntry
from parser_parcelables import _parse_write_to_parcel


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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
        ParcelableEntry(
            name="identity", name_source="getter", type="com.example.Identity", parcel_method="writeToParcel"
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
    assert _parse_write_to_parcel(lines, {}) == []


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
    assert _parse_write_to_parcel(lines, {}) == [
        ParcelableEntry(name="mStartTime", name_source="field", type="java.util.Date", parcel_method="writeLong"),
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == []


def test_parse_write_to_parcel_object_null_check_is_not_an_entry():
    lines = _write_to_parcel(
        [
            "const/4 v1, 0x1",
            "iget-object v0, p0, Lcom/example/Foo;->mChild:Lcom/example/Bar;",
            "if-eqz v0, :cond_9",
            "invoke-virtual {p1, v1}, Landroid/os/Parcel;->writeInt(I)V",
            ":cond_9",
            "return-void",
        ]
    )
    assert _parse_write_to_parcel(lines, {}) == []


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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == [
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
    assert _parse_write_to_parcel(lines, {}) == []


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
    assert _parse_write_to_parcel(lines, {}) == []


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
    assert _parse_write_to_parcel(lines, {}) == []
