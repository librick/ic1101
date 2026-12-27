import pytest

from utils import DuplicateKeyError, PathNotUnderAnyRootError, add_unique, path_relative_to_root


def test_path_relative_to_root_starts_with_dot_slash():
    assert path_relative_to_root("/out/vendor-app-smali/App/com/Foo.smali", ["/out/vendor-app-smali"]) == (
        "./vendor-app-smali/App/com/Foo.smali"
    )


def test_path_relative_to_root_uses_the_root_the_path_is_under():
    roots = ["/out/vendor-app-smali", "/out/vendor-framework-smali"]
    assert path_relative_to_root("/out/vendor-framework-smali/Lib/com/Foo.smali", roots) == (
        "./vendor-framework-smali/Lib/com/Foo.smali"
    )


def test_path_relative_to_root_outside_every_root():
    with pytest.raises(PathNotUnderAnyRootError):
        path_relative_to_root("/elsewhere/com/Foo.smali", ["/out/vendor-app-smali"])


def test_add_unique_adds_a_new_key():
    mapping = {"a": 1}
    add_unique(mapping, "b", 2)
    assert mapping == {"a": 1, "b": 2}


def test_add_unique_rejects_an_existing_key():
    mapping = {"a": 1}
    with pytest.raises(DuplicateKeyError):
        add_unique(mapping, "a", 2)
    assert mapping == {"a": 1}
