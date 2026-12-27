import io

import yaml

from models_aidl import Arg, Interface, Method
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
    assert yaml.safe_load(stream.getvalue()) == [
        {
            "name": "com.example.IFoo",
            "descriptor": "com.example.IFoo",
            "is_callback": False,
            "stub": "./root/com/example/IFoo$Stub.smali",
            "proxy": "./root/com/example/IFoo$Stub$Proxy.smali",
            "constants": [],
            "methods": [
                {
                    "name": "run",
                    "transaction_code": 1,
                    "is_oneway": True,
                    "args": [{"name": "mode", "type": "int", "direction": "in"}],
                    "return_type": "void",
                }
            ],
        }
    ]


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
    written = yaml.safe_load(stream.getvalue())[0]
    assert (written["name"], written["descriptor"]) == ("com.example.IFoo", "com.other.IRenamed")
