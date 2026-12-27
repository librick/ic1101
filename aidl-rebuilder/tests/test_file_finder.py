from pathlib import Path

from file_finder import file_finder_parcelables


def _write_smali(root: Path, relative_path: str, lines: list[str]) -> str:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return str(path)


def _find_parcelables(tmp_path: Path) -> list[str]:
    dirs = [tmp_path / "vendor-app-smali", tmp_path / "vendor-framework-smali", tmp_path / "system-framework-smali"]
    for smali_dir in dirs:
        smali_dir.mkdir(exist_ok=True)
    return file_finder_parcelables(*(str(smali_dir) for smali_dir in dirs)).find()


def test_file_finder_parcelables_finds_top_level_and_nested_classes(tmp_path: Path):
    top_level = _write_smali(
        tmp_path,
        "vendor-app-smali/App/com/honda/example/Foo.smali",
        [
            ".class public Lcom/honda/example/Foo;",
            ".super Ljava/lang/Object;",
            ".implements Landroid/os/Parcelable;",
        ],
    )
    nested = _write_smali(
        tmp_path,
        "vendor-app-smali/App/com/honda/example/Outer$Inner.smali",
        [
            ".class public Lcom/honda/example/Outer$Inner;",
            ".super Ljava/lang/Object;",
            ".implements Landroid/os/Parcelable;",
        ],
    )
    assert _find_parcelables(tmp_path) == sorted([top_level, nested])


def test_file_finder_parcelables_skips_creator_class(tmp_path: Path):
    _write_smali(
        tmp_path,
        "vendor-app-smali/App/com/honda/example/Foo$1.smali",
        [
            ".class final Lcom/honda/example/Foo$1;",
            ".super Ljava/lang/Object;",
            ".implements Landroid/os/Parcelable$Creator;",
        ],
    )
    assert _find_parcelables(tmp_path) == []


def test_file_finder_parcelables_skips_class_outside_vendor_packages(tmp_path: Path):
    _write_smali(
        tmp_path,
        "system-framework-smali/framework/android/os/Bundle.smali",
        [
            ".class public final Landroid/os/Bundle;",
            ".super Ljava/lang/Object;",
            ".implements Landroid/os/Parcelable;",
        ],
    )
    assert _find_parcelables(tmp_path) == []


def test_file_finder_parcelables_keeps_first_copy_of_a_class(tmp_path: Path):
    lines = [
        ".class public Lcom/honda/example/Foo;",
        ".super Ljava/lang/Object;",
        ".implements Landroid/os/Parcelable;",
    ]
    app_copy = _write_smali(tmp_path, "vendor-app-smali/App/com/honda/example/Foo.smali", lines)
    _write_smali(tmp_path, "vendor-framework-smali/Lib/com/honda/example/Foo.smali", lines)
    assert _find_parcelables(tmp_path) == [app_copy]
