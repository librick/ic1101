from typing import IO

import yaml

from models_parcelable import Parcelable, ParcelableEntry, ParcelableEntryPart
from utils import add_unique, path_relative_to_root
from writers.parcelable_writer import ParcelableWriter


class ParcelableWriterYaml(ParcelableWriter):
    """Writes Parcelables to a YAML stream.

    The document is a mapping from each Parcelable's fully qualified name to its
    definition.
    """

    def __init__(self, stream: IO[str]):
        self._stream = stream

    def write(self, parcelables: list[Parcelable], smali_dirs: list[str]) -> None:
        output: dict[str, dict] = {}
        for p in parcelables:
            rel_path = path_relative_to_root(p.source_file, smali_dirs) if p.source_file else None
            add_unique(
                output,
                f"{p.package}.{p.class_name}" if p.package else p.class_name,
                {
                    "source_file": rel_path,
                    "serialization": [self._entry_to_dict(e) for e in p.serialization],
                },
            )
        yaml.dump(
            output,
            self._stream,
            default_flow_style=False,
            sort_keys=False,
            allow_unicode=True,
        )

    def _entry_to_dict(self, entry: ParcelableEntry) -> dict:
        result: dict = {
            "name": entry.name,
            "name_source": entry.name_source,
            "type": entry.type,
            "parcel_method": entry.parcel_method,
        }
        if entry.elements is not None:
            result["elements"] = entry.elements
        if entry.writes is not None:
            result["writes"] = entry.writes
        if entry.null_value is not None:
            result["null_value"] = entry.null_value
        if entry.written_if is not None:
            result["written_if"] = entry.written_if
        if entry.per_entry is not None:
            result["per_entry"] = [self._part_to_dict(part) for part in entry.per_entry]
        return result

    def _part_to_dict(self, part: ParcelableEntryPart) -> dict:
        result: dict = {
            "part": part.part,
            "type": part.type,
            "parcel_method": part.parcel_method,
        }
        if part.writes is not None:
            result["writes"] = part.writes
        return result
