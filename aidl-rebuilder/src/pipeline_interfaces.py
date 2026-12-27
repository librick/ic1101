from models_aidl import Interface
from parser_interfaces import parse_interfaces


def run_pipeline_interfaces(
    proxy_paths: list[str],
    stub_paths: list[str],
) -> list[Interface]:
    """Parses proxy and stub files into AIDL interfaces."""
    return parse_interfaces(proxy_paths, stub_paths)
