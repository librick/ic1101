from pathlib import Path

from models_aidl import Arg, Constant, Method
import pytest

from parser_interfaces import (
    ProxyClassError,
    ProxyClassMetadata,
    StubPathError,
    _parse_constants_from_interface_file,
    _parse_proxy_class_metadata,
    _parse_proxy_file,
)

_TRANSACT = [
    "iget-object v3, p0, Lcom/example/IFoo$Stub$Proxy;->mRemote:Landroid/os/IBinder;",
    "const/4 v4, 0x2",
    "const/4 v5, 0x0",
    "invoke-interface {v3, v4, v0, v1, v5}, Landroid/os/IBinder;->transact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z",
    "invoke-virtual {v1}, Landroid/os/Parcel;->readException()V",
]


def _parse_proxy_method(tmp_path: Path, descriptor: str, before: list[str], after: list[str]) -> Method:
    """Parse one proxy method whose body is `before`, a transact call, then `after`."""
    lines = [
        ".class Lcom/example/IFoo$Stub$Proxy;",
        f".method public {descriptor}",
        *before,
        *_TRANSACT,
        *after,
        ".end method",
    ]
    proxy_path = tmp_path / "IFoo$Stub$Proxy.smali"
    proxy_path.write_text("\n".join(lines) + "\n")
    methods = _parse_proxy_file(str(proxy_path))
    assert len(methods) == 1
    return methods[0]


def _parse_proxy_args(tmp_path: Path, descriptor: str, before: list[str], after: list[str]) -> list[Arg]:
    return _parse_proxy_method(tmp_path, descriptor, before, after).args


def _signature_annotation(fragments: list[str]) -> list[str]:
    return [
        ".annotation system Ldalvik/annotation/Signature;",
        "value = {",
        *[f'"{fragment}",' for fragment in fragments],
        "}",
        ".end annotation",
    ]


def test_parse_proxy_file_return_type_without_signature_is_erased(tmp_path: Path):
    method = _parse_proxy_method(tmp_path, "getItems(I)Ljava/util/List;", before=[], after=[])
    assert method.return_type == "java.util.List"


def test_parse_proxy_file_return_type_from_signature_is_generic(tmp_path: Path):
    method = _parse_proxy_method(
        tmp_path,
        "getItems(I)Ljava/util/List;",
        before=_signature_annotation(["(I)", "Ljava/util/List", "<", "Lcom/example/Item;", ">;"]),
        after=[],
    )
    assert method.return_type == "java.util.List<com.example.Item>"
    assert method.args == [Arg(type="int", name=None, direction="in")]


def test_parse_proxy_file_generic_argument_keeps_plain_return_type(tmp_path: Path):
    method = _parse_proxy_method(
        tmp_path,
        "setItems(Ljava/util/List;)I",
        before=_signature_annotation(["(", "Ljava/util/List", "<", "Lcom/example/Item;", ">;)I"]),
        after=[],
    )
    assert method.return_type == "int"
    assert method.args == [Arg(type="java.util.List<com.example.Item>", name=None, direction="in")]


def test_parse_proxy_file_parcelable_read_from_parcel_is_out(tmp_path: Path):
    args = _parse_proxy_args(
        tmp_path,
        "getError(Lcom/example/Error;)I",
        before=[],
        after=["invoke-virtual {p1, v1}, Lcom/example/Error;->readFromParcel(Landroid/os/Parcel;)V"],
    )
    assert args == [Arg(type="com.example.Error", name=None, direction="out")]


def test_parse_proxy_file_parcelable_written_and_read_is_inout(tmp_path: Path):
    args = _parse_proxy_args(
        tmp_path,
        "update(Lcom/example/Error;)V",
        before=["invoke-virtual {p1, v0, v2}, Lcom/example/Error;->writeToParcel(Landroid/os/Parcel;I)V"],
        after=["invoke-virtual {p1, v1}, Lcom/example/Error;->readFromParcel(Landroid/os/Parcel;)V"],
    )
    assert args == [Arg(type="com.example.Error", name=None, direction="inout")]


def test_parse_proxy_file_array_with_only_length_written_is_out(tmp_path: Path):
    args = _parse_proxy_args(
        tmp_path,
        "getTime([J)I",
        before=[
            "array-length v3, p1",
            "invoke-virtual {v0, v3}, Landroid/os/Parcel;->writeInt(I)V",
        ],
        after=["invoke-virtual {v1, p1}, Landroid/os/Parcel;->readLongArray([J)V"],
    )
    assert args == [Arg(type="long[]", name=None, direction="out")]


def test_parse_proxy_file_array_written_and_read_is_inout(tmp_path: Path):
    args = _parse_proxy_args(
        tmp_path,
        "getArtWork(I[Lcom/example/Artwork;)I",
        before=[
            "invoke-virtual {v0, p1}, Landroid/os/Parcel;->writeInt(I)V",
            "invoke-virtual {v0, p2, v3}, Landroid/os/Parcel;->writeTypedArray([Landroid/os/Parcelable;I)V",
        ],
        after=[
            "sget-object v3, Lcom/example/Artwork;->CREATOR:Landroid/os/Parcelable$Creator;",
            "invoke-virtual {v1, p2, v3}, Landroid/os/Parcel;->readTypedArray([Ljava/lang/Object;Landroid/os/Parcelable$Creator;)V",
        ],
    )
    assert args == [
        Arg(type="int", name=None, direction="in"),
        Arg(type="com.example.Artwork[]", name=None, direction="inout"),
    ]


def test_parse_proxy_file_array_after_wide_argument_is_out(tmp_path: Path):
    args = _parse_proxy_args(
        tmp_path,
        "getSamples(J[I)V",
        before=["invoke-virtual {v0, p1, p2}, Landroid/os/Parcel;->writeLong(J)V"],
        after=["invoke-virtual {v1, p3}, Landroid/os/Parcel;->readIntArray([I)V"],
    )
    assert args == [
        Arg(type="long", name=None, direction="in"),
        Arg(type="int[]", name=None, direction="out"),
    ]


def test_parse_proxy_file_reply_reads_without_arguments_leave_args_in(tmp_path: Path):
    args = _parse_proxy_args(
        tmp_path,
        "getName(I[I)Ljava/lang/String;",
        before=[
            "invoke-virtual {v0, p1}, Landroid/os/Parcel;->writeInt(I)V",
            "invoke-virtual {v0, p2}, Landroid/os/Parcel;->writeIntArray([I)V",
        ],
        after=[
            "invoke-virtual {v1}, Landroid/os/Parcel;->readInt()I",
            "move-result v2",
            "invoke-virtual {v1}, Landroid/os/Parcel;->readString()Ljava/lang/String;",
        ],
    )
    assert args == [
        Arg(type="int", name=None, direction="in"),
        Arg(type="int[]", name=None, direction="in"),
    ]


def _write_proxy(root: Path, relative_path: str, class_line: str) -> str:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(class_line + "\n.super Ljava/lang/Object;\n")
    return str(path)


def test_parse_proxy_class_metadata(tmp_path: Path):
    path = _write_proxy(
        tmp_path,
        "vendor-app-smali/App/com/example/service/IFoo$Stub$Proxy.smali",
        ".class Lcom/example/service/IFoo$Stub$Proxy;",
    )
    assert _parse_proxy_class_metadata(path) == ProxyClassMetadata(interface_name="IFoo", package="com.example.service")


def test_parse_proxy_class_metadata_ignores_directories_above_the_package(tmp_path: Path):
    path = _write_proxy(
        tmp_path,
        "android/com/checkout/vendor-app-smali/App/com/example/IFoo$Stub$Proxy.smali",
        ".class Lcom/example/IFoo$Stub$Proxy;",
    )
    assert _parse_proxy_class_metadata(path) == ProxyClassMetadata(interface_name="IFoo", package="com.example")


def test_parse_proxy_class_metadata_with_other_package_root(tmp_path: Path):
    path = _write_proxy(
        tmp_path,
        "vendor-app-smali/App/de/example/IFoo$Stub$Proxy.smali",
        ".class Lde/example/IFoo$Stub$Proxy;",
    )
    assert _parse_proxy_class_metadata(path) == ProxyClassMetadata(interface_name="IFoo", package="de.example")


def test_parse_proxy_class_metadata_for_interface_nested_in_a_class(tmp_path: Path):
    path = _write_proxy(
        tmp_path,
        "vendor-app-smali/App/com/example/Outer$IInner$Stub$Proxy.smali",
        ".class Lcom/example/Outer$IInner$Stub$Proxy;",
    )
    assert _parse_proxy_class_metadata(path) == ProxyClassMetadata(interface_name="Outer$IInner", package="com.example")


def test_parse_proxy_class_metadata_without_class_directive(tmp_path: Path):
    path = _write_proxy(tmp_path, "com/example/IFoo$Stub$Proxy.smali", "# no class line")
    with pytest.raises(ProxyClassError):
        _parse_proxy_class_metadata(path)


def test_parse_proxy_class_metadata_for_class_that_is_not_a_proxy(tmp_path: Path):
    path = _write_proxy(tmp_path, "com/example/IFoo$Stub$Proxy.smali", ".class public Lcom/example/Other;")
    with pytest.raises(ProxyClassError):
        _parse_proxy_class_metadata(path)


_STUB_LINES = [
    ".class public abstract Lcom/example/IFoo$Stub;",
    ".super Landroid/os/Binder;",
    ".implements Lcom/example/IFoo;",
    '.field private static final DESCRIPTOR:Ljava/lang/String; = "com.example.IFoo"',
    ".field static final TRANSACTION_run:I = 0x1",
]


def _write_interface_and_stub(root: Path, interface_lines: list[str] | None) -> str:
    """Write IFoo$Stub.smali, and IFoo.smali when its lines are given; return the stub path."""
    package_dir = root / "com" / "example"
    package_dir.mkdir(parents=True)
    stub_path = package_dir / "IFoo$Stub.smali"
    stub_path.write_text("\n".join(_STUB_LINES) + "\n")
    if interface_lines is not None:
        (package_dir / "IFoo.smali").write_text("\n".join(interface_lines) + "\n")
    return str(stub_path)


def test_parse_constants_from_interface_file(tmp_path: Path):
    stub_path = _write_interface_and_stub(
        tmp_path,
        [
            ".class public interface abstract Lcom/example/IFoo;",
            ".super Ljava/lang/Object;",
            ".implements Landroid/os/IInterface;",
            ".field public static final MODE_FAST:I = 0x1",
            '.field public static final NAME:Ljava/lang/String; = "foo"',
            ".method public abstract run()V",
            ".end method",
        ],
    )
    assert _parse_constants_from_interface_file(stub_path) == [
        Constant(name="MODE_FAST", type="int", value="0x1"),
        Constant(name="NAME", type="java.lang.String", value='"foo"'),
    ]


def test_parse_constants_from_interface_file_without_constants(tmp_path: Path):
    stub_path = _write_interface_and_stub(
        tmp_path,
        [
            ".class public interface abstract Lcom/example/IFoo;",
            ".super Ljava/lang/Object;",
            ".method public abstract run()V",
            ".end method",
        ],
    )
    assert _parse_constants_from_interface_file(stub_path) == []


def test_parse_constants_from_interface_file_keeps_constant_named_like_a_transaction(tmp_path: Path):
    stub_path = _write_interface_and_stub(
        tmp_path,
        [
            ".class public interface abstract Lcom/example/IFoo;",
            ".super Ljava/lang/Object;",
            ".field public static final TRANSACTION_TIMEOUT:I = 0x1388",
        ],
    )
    assert _parse_constants_from_interface_file(stub_path) == [
        Constant(name="TRANSACTION_TIMEOUT", type="int", value="0x1388"),
    ]


def test_parse_constants_from_interface_file_missing_interface_file(tmp_path: Path):
    stub_path = _write_interface_and_stub(tmp_path, None)
    with pytest.raises(OSError):
        _parse_constants_from_interface_file(stub_path)


def test_parse_constants_from_interface_file_rejects_path_that_is_not_a_stub(tmp_path: Path):
    with pytest.raises(StubPathError):
        _parse_constants_from_interface_file(str(tmp_path / "IFoo.smali"))


def _write_proxy_methods(tmp_path: Path, methods: list[list[str]]) -> str:
    lines = [".class Lcom/example/IFoo$Stub$Proxy;"]
    for method in methods:
        lines += method
    proxy_path = tmp_path / "IFoo$Stub$Proxy.smali"
    proxy_path.write_text("\n".join(lines) + "\n")
    return str(proxy_path)


_ONEWAY_METHOD = [
    ".method public first()V",
    "const/4 v4, 0x7",
    "const/4 v5, 0x1",
    "invoke-interface {v3, v4, v0, v1, v5}, Landroid/os/IBinder;->transact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z",
    ".end method",
]


def test_parse_proxy_file_reads_code_and_flags_from_constants(tmp_path: Path):
    methods = _parse_proxy_file(_write_proxy_methods(tmp_path, [_ONEWAY_METHOD]))
    assert [(m.name, m.transaction_code, m.is_oneway) for m in methods] == [("first", 7, True)]


def test_parse_proxy_file_does_not_take_code_or_flags_from_an_earlier_method(tmp_path: Path):
    second = [
        ".method public second()V",
        "sget v4, Lcom/example/IFoo$Stub;->TRANSACTION_second:I",
        "move v5, v6",
        "invoke-interface {v3, v4, v0, v1, v5}, Landroid/os/IBinder;->transact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z",
        ".end method",
    ]
    methods = _parse_proxy_file(_write_proxy_methods(tmp_path, [_ONEWAY_METHOD, second]))
    assert [(m.name, m.transaction_code, m.is_oneway) for m in methods] == [
        ("first", 7, True),
        ("second", None, False),
    ]


def test_parse_proxy_file_takes_the_nearest_constant_in_the_method(tmp_path: Path):
    method = [
        ".method public third()V",
        "const/4 v4, 0x1",
        "invoke-virtual {v0, v4}, Landroid/os/Parcel;->writeInt(I)V",
        "const/16 v4, 0x8c",
        "const/4 v5, 0x0",
        "invoke-interface {v3, v4, v0, v1, v5}, Landroid/os/IBinder;->transact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z",
        ".end method",
    ]
    methods = _parse_proxy_file(_write_proxy_methods(tmp_path, [method]))
    assert [(m.name, m.transaction_code, m.is_oneway) for m in methods] == [("third", 140, False)]
