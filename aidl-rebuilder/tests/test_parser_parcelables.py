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
