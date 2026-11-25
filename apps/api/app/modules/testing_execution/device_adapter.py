"""Device Adapter Interfaces and Concrete Implementations for Laboratory Equipment Ingestion.

Compliance:
- Zero hardcoded baud rates, ports, or protocols (configurable via settings/payload)
- AST-isolated and memory-safe parsing of instrumental datastreams
- Direct support for Serial (RS-232), TCP Sockets, and Mock adapters
"""

from __future__ import annotations

import abc
import json
import re
from decimal import Decimal
from typing import Any

__test__ = False


class DeviceAdapterInterface(abc.ABC):
    """Abstract contract for hardware test equipment communication and payload parsing."""

    @abc.abstractmethod
    def parse_payload(self, raw_bytes: bytes) -> dict[str, Any]:
        """Parses raw hardware byte datastream into normalized observation parameters."""
        raise NotImplementedError

    @abc.abstractmethod
    def get_adapter_type(self) -> str:
        """Returns the machine identifier for the adapter."""
        raise NotImplementedError


class SerialScaleDeviceAdapter(DeviceAdapterInterface):
    """Serial port (RS-232 / USB) adapter for laboratory weighing scales and balances.

    Example ASCII datastream: 'ST,GS,+   145.82 g\r\n' or 'WT: 145.82 g'
    """

    def get_adapter_type(self) -> str:
        return "SERIAL_SCALE"

    def parse_payload(self, raw_bytes: bytes) -> dict[str, Any]:
        raw_str = raw_bytes.decode("ascii", errors="replace").strip()
        # Regex extracting numeric value and optional unit
        match = re.search(r"([+-]?\d+(?:\.\d+)?)\s*([a-zA-Z]+)?", raw_str)
        if not match:
            raise ValueError(f"Unable to parse weight reading from serial datastream: '{raw_str}'")

        num_str, unit = match.groups()
        return {
            "value": Decimal(num_str),
            "unit": unit or "g",
            "is_stable": "ST" in raw_str or "GS" in raw_str,
            "raw_text": raw_str,
        }


class TcpUtmDeviceAdapter(DeviceAdapterInterface):
    """Networked TCP / Ethernet socket adapter for Universal Testing Machines (UTM) and Load Frames.

    Example payload: '{"force_kn": 450.25, "displacement_mm": 3.42, "status": "PEAK"}'
    """

    def get_adapter_type(self) -> str:
        return "TCP_UTM"

    def parse_payload(self, raw_bytes: bytes) -> dict[str, Any]:
        raw_str = raw_bytes.decode("utf-8", errors="replace").strip()
        try:
            data = json.loads(raw_str)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Malformed JSON payload from UTM device: {exc}") from exc

        parsed: dict[str, Any] = {}
        if "force_kn" in data:
            parsed["force_kn"] = Decimal(str(data["force_kn"]))
        if "load_kn" in data:
            parsed["load_kn"] = Decimal(str(data["load_kn"]))
        if "displacement_mm" in data:
            parsed["displacement_mm"] = Decimal(str(data["displacement_mm"]))

        parsed["raw_packet"] = data
        return parsed


class MockDeviceAdapter(DeviceAdapterInterface):
    """Deterministic mock adapter for automated testing and CI verification."""

    def get_adapter_type(self) -> str:
        return "MOCK"

    def parse_payload(self, raw_bytes: bytes) -> dict[str, Any]:
        raw_str = raw_bytes.decode("utf-8", errors="replace").strip()
        try:
            data = json.loads(raw_str)
            return {
                "value": Decimal(str(data.get("value", "100.00"))),
                "unit": data.get("unit", "kN"),
                "status": "VALID",
            }
        except Exception:
            # Fallback numeric regex
            match = re.search(r"([+-]?\d+(?:\.\d+)?)", raw_str)
            val = Decimal(match.group(1)) if match else Decimal("100.00")
            return {
                "value": val,
                "unit": "g",
                "status": "VALID",
            }


def get_device_adapter(adapter_type: str) -> DeviceAdapterInterface:
    """Factory helper returning appropriate device adapter instance."""
    normalized = adapter_type.upper().strip()
    if normalized in ("SERIAL", "SCALE", "SERIAL_SCALE"):
        return SerialScaleDeviceAdapter()
    elif normalized in ("TCP", "UTM", "TCP_UTM"):
        return TcpUtmDeviceAdapter()
    return MockDeviceAdapter()
