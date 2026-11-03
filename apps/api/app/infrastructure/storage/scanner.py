"""Pluggable malware scanning interface and implementations.

Provides:
- Abstract MalwareScannerInterface.
- DevStubScanner: Detects standard EICAR anti-malware test signature for fast,
  reliable unit/integration testing without running ClamAV.
- ClamAVScanner: Full TCP zINSTREAM protocol client communicating with ClamAV daemon.
- Factory provider selecting appropriate scanner based on application settings.
"""

import asyncio
import logging
import struct
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.core.config import Settings
from app.infrastructure.storage.exceptions import StorageMalwareDetectedError

logger = logging.getLogger("app.infrastructure.storage.scanner")

# Standard EICAR antivirus test signature (RFC / CARO standard)
EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@dataclass(frozen=True)
class ScanResult:
    """Immutable result of a malware scan invocation."""

    is_clean: bool
    virus_name: str | None
    scanner_engine: str
    scanned_bytes: int


class MalwareScannerInterface(ABC):
    """Abstract interface for file malware scanning engines."""

    @abstractmethod
    async def scan_bytes(self, data: bytes, filename: str = "") -> ScanResult:
        """Scans in-memory file bytes for malicious content."""
        pass


class DevStubScanner(MalwareScannerInterface):
    """Development and testing malware scanner.

    Flags payloads containing the standard EICAR test string as malware,
    allowing zero-infrastructure deterministic test execution.
    """

    def __init__(self) -> None:
        self.engine_name = "dev-stub-scanner"

    async def scan_bytes(self, data: bytes, filename: str = "") -> ScanResult:
        scanned_len = len(data)
        if EICAR_SIGNATURE in data:
            logger.warning(
                "DevStubScanner: EICAR test signature identified in uploaded payload '%s'",
                filename,
            )
            return ScanResult(
                is_clean=False,
                virus_name="EICAR-Test-Signature",
                scanner_engine=self.engine_name,
                scanned_bytes=scanned_len,
            )

        return ScanResult(
            is_clean=True,
            virus_name=None,
            scanner_engine=self.engine_name,
            scanned_bytes=scanned_len,
        )


class ClamAVScanner(MalwareScannerInterface):
    """Production ClamAV TCP client communicating with clamd daemon via zINSTREAM."""

    def __init__(
        self,
        host: str = "clamav",
        port: int = 3310,
        timeout_seconds: float = 10.0,
        fail_closed: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout_seconds
        self.fail_closed = fail_closed
        self.engine_name = "clamav-daemon"

    async def scan_bytes(self, data: bytes, filename: str = "") -> ScanResult:
        scanned_len = len(data)
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port),
                timeout=self.timeout,
            )

            # ClamAV INSTREAM protocol command
            writer.write(b"zINSTREAM\x00")
            await writer.drain()

            # Stream payload in chunks of up to 64KB
            chunk_size = 64 * 1024
            offset = 0
            while offset < scanned_len:
                chunk = data[offset : offset + chunk_size]
                chunk_len = len(chunk)
                # 4-byte big-endian chunk length header
                writer.write(struct.pack("!I", chunk_len))
                writer.write(chunk)
                await writer.drain()
                offset += chunk_size

            # Terminate stream with zero-length chunk
            writer.write(struct.pack("!I", 0))
            await writer.drain()

            # Read response: e.g. "stream: OK\x00" or "stream: <virus> FOUND\x00"
            raw_response = await asyncio.wait_for(reader.read(4096), timeout=self.timeout)
            writer.close()
            await writer.wait_closed()

            response = raw_response.decode("utf-8", errors="replace").strip("\x00 \r\n")
            if "FOUND" in response:
                parts = response.split("FOUND")
                virus = parts[0].replace("stream:", "").strip() if parts else "Unknown-Virus"
                logger.warning("ClamAV detected malware '%s' in file '%s'", virus, filename)
                return ScanResult(
                    is_clean=False,
                    virus_name=virus,
                    scanner_engine=self.engine_name,
                    scanned_bytes=scanned_len,
                )

            return ScanResult(
                is_clean=True,
                virus_name=None,
                scanner_engine=self.engine_name,
                scanned_bytes=scanned_len,
            )

        except Exception as exc:
            logger.error("ClamAV daemon connection failed (%s:%s): %s", self.host, self.port, exc)
            if self.fail_closed:
                raise StorageMalwareDetectedError(
                    "Unable to verify file safety: Malware scan service unavailable "
                    "(fail-closed policy)"
                ) from exc

            logger.warning("Failing open on ClamAV error due to scanner policy")
            return ScanResult(
                is_clean=True,
                virus_name=None,
                scanner_engine=f"{self.engine_name}-fail-open",
                scanned_bytes=scanned_len,
            )


def get_malware_scanner(settings: Settings) -> MalwareScannerInterface:
    """Factory creating the configured malware scanner implementation."""
    if settings.clamav_enabled:
        return ClamAVScanner(
            host=settings.clamav_host,
            port=settings.clamav_port,
        )
    return DevStubScanner()
