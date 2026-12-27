from pathlib import Path

from models_aidl import Arg, Method
from parser_interfaces import _parse_proxy_file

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
