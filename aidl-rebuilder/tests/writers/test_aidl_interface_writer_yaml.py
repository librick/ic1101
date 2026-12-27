import io

import pytest
import yaml

from models_aidl import Arg, Interface, Method
from utils import DuplicateKeyError
from writers.aidl_interface_writer_yaml import AidlInterfaceWriterYaml


def test_write_interface():
    interface = Interface(
        interface_name="IFoo",
        package="com.example",
        descriptor="com.example.IFoo",
        is_callback=False,
        stub="/smali/root/com/example/IFoo$Stub.smali",
        proxy="/smali/root/com/example/IFoo$Stub$Proxy.smali",
        methods=[
            Method(
                name="run",
                args=[Arg(type="int", name="mode", direction="in")],
                return_type="void",
                is_oneway=True,
                transaction_code=1,
            )
        ],
        constants=[],
    )
    stream = io.StringIO()
    AidlInterfaceWriterYaml(stream).write([interface], ["/smali/root"])
    assert yaml.safe_load(stream.getvalue()) == {
        "com.example.IFoo": {
            "descriptor": "com.example.IFoo",
            "is_callback": False,
            "stub": "./root/com/example/IFoo$Stub.smali",
            "proxy": "./root/com/example/IFoo$Stub$Proxy.smali",
            "constants": [],
            "methods": {
                "run": {
                    "transaction_code": 1,
                    "is_oneway": True,
                    "args": [{"name": "mode", "type": "int", "direction": "in"}],
                    "return_type": "void",
                }
            },
        }
    }


def test_write_interface_keeps_descriptor_that_differs_from_the_class_name():
    interface = Interface(
        interface_name="IFoo",
        package="com.example",
        descriptor="com.other.IRenamed",
        is_callback=False,
        stub="/smali/root/com/example/IFoo$Stub.smali",
        proxy="/smali/root/com/example/IFoo$Stub$Proxy.smali",
    )
    stream = io.StringIO()
    AidlInterfaceWriterYaml(stream).write([interface], ["/smali/root"])
    assert yaml.safe_load(stream.getvalue())["com.example.IFoo"]["descriptor"] == "com.other.IRenamed"


def _interface(methods: list[Method]) -> Interface:
    return Interface(
        interface_name="IFoo",
        package="com.example",
        descriptor="com.example.IFoo",
        is_callback=False,
        stub="/smali/root/com/example/IFoo$Stub.smali",
        proxy="/smali/root/com/example/IFoo$Stub$Proxy.smali",
        methods=methods,
    )


def _method(name: str, transaction_code: int) -> Method:
    return Method(name=name, args=[], return_type="void", is_oneway=False, transaction_code=transaction_code)


def test_write_interface_keeps_method_order():
    stream = io.StringIO()
    AidlInterfaceWriterYaml(stream).write([_interface([_method("zeta", 1), _method("alpha", 2)])], ["/smali/root"])
    assert list(yaml.safe_load(stream.getvalue())["com.example.IFoo"]["methods"]) == ["zeta", "alpha"]


def test_write_interface_without_methods_has_an_empty_mapping():
    stream = io.StringIO()
    AidlInterfaceWriterYaml(stream).write([_interface([])], ["/smali/root"])
    assert yaml.safe_load(stream.getvalue())["com.example.IFoo"]["methods"] == {}


def test_write_interfaces_with_the_same_name_is_an_error():
    with pytest.raises(DuplicateKeyError):
        AidlInterfaceWriterYaml(io.StringIO()).write([_interface([]), _interface([])], ["/smali/root"])


def test_write_interface_with_two_methods_of_the_same_name_is_an_error():
    with pytest.raises(DuplicateKeyError):
        AidlInterfaceWriterYaml(io.StringIO()).write(
            [_interface([_method("run", 1), _method("run", 2)])], ["/smali/root"]
        )
