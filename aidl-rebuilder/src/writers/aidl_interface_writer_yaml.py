from typing import IO

import yaml

from models_aidl import Interface
from utils import add_unique, path_relative_to_root
from writers.aidl_interface_writer import AidlInterfaceWriter


class AidlInterfaceWriterYaml(AidlInterfaceWriter):
    """Serializes Interface objects to YAML.

    The document is a mapping from each interface's fully qualified name to its
    definition. An interface's methods are a mapping from method name to method.
    """

    def __init__(self, stream: IO[str]) -> None:
        self._stream = stream

    def write(self, interfaces: list[Interface], smali_dirs: list[str]) -> None:
        output: dict[str, dict] = {}
        for iface in interfaces:
            name = f"{iface.package}.{iface.interface_name}" if iface.package else iface.interface_name
            add_unique(output, name, self._to_dict(iface, smali_dirs))
        yaml.dump(
            output,
            self._stream,
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
        )

    def _to_dict(self, iface: Interface, smali_dirs: list[str]) -> dict:
        def rel(path):
            return "./" + path_relative_to_root(path, smali_dirs)

        methods: dict[str, dict] = {}
        for m in iface.methods:
            add_unique(
                methods,
                m.name,
                {
                    "transaction_code": m.transaction_code,
                    "is_oneway": m.is_oneway,
                    "args": [{"name": a.name, "type": a.type, "direction": a.direction} for a in m.args],
                    "return_type": m.return_type,
                },
            )

        return {
            "descriptor": iface.descriptor,
            "is_callback": iface.is_callback,
            "stub": rel(iface.stub),
            "proxy": rel(iface.proxy),
            "constants": [
                {
                    "name": c.name,
                    "type": c.type,
                    "value": c.value,
                }
                for c in iface.constants
            ],
            "methods": methods,
        }
