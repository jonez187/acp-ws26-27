"""Entpacken von ZIP- und GZ-Dateien, ausschließlich im Arbeitsspeicher."""

import gzip
import io
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.activity_import.types import ImportFileError

ACTIVITY_SUFFIXES = (".fit", ".gpx", ".tcx")
SUPPORTED_SUFFIXES = (*ACTIVITY_SUFFIXES, ".zip", ".gz")

# Schutz vor Archiven, die entpackt riesig werden ("Zip-Bombe").
MAX_FILE_BYTES = 50 * 1024 * 1024
# Das Auslesen dauert etwa 1 bis 2 Sekunden pro FIT-Datei. Mit dieser Grenze
# bleibt ein Upload im Rahmen weniger Minuten.
MAX_FILES_PER_ARCHIVE = 100


@dataclass(frozen=True)
class ActivityFile:
    """Eine einzelne Datei. error ist gesetzt, wenn sie nicht lesbar war."""

    name: str
    content: bytes = b""
    error: str | None = None


def unpack(filename: str, content: bytes) -> Iterator[ActivityFile]:
    """Liefert die enthaltenen Aktivitätsdateien, bei einfachen Dateien genau eine."""
    lower_name = filename.lower()
    if lower_name.endswith(".zip"):
        yield from _unpack_zip(filename, content)
    elif lower_name.endswith(".gz"):
        yield _unpack_gzip(filename, content)
    elif len(content) > MAX_FILE_BYTES:
        yield ActivityFile(filename, error="Die Datei ist zu groß.")
    else:
        yield ActivityFile(filename, content)


def _unpack_gzip(filename: str, content: bytes) -> ActivityFile:
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(content)) as file:
            return ActivityFile(filename[: -len(".gz")], _read_limited(file))
    except ImportFileError as error:
        return ActivityFile(filename, error=str(error))
    except (OSError, EOFError, zlib.error):
        return ActivityFile(filename, error="Die GZ-Datei ist beschädigt.")


def _unpack_zip(filename: str, content: bytes) -> Iterator[ActivityFile]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, ValueError, NotImplementedError, OSError):
        yield ActivityFile(filename, error="Die ZIP-Datei ist beschädigt.")
        return

    with archive:
        members = [info for info in archive.infolist() if _is_activity(info.filename)]
        if not members:
            yield ActivityFile(
                filename, error="Die ZIP-Datei enthält keine FIT-, GPX- oder TCX-Dateien."
            )
            return
        if len(members) > MAX_FILES_PER_ARCHIVE:
            yield ActivityFile(
                filename,
                error=f"Die ZIP-Datei enthält {len(members)} Aktivitäten, möglich sind "
                f"höchstens {MAX_FILES_PER_ARCHIVE}. Bitte lade sie in mehreren Teilen hoch.",
            )
            return
        for info in members:
            yield _unpack_member(filename, archive, info)


def _unpack_member(
    archive_name: str, archive: zipfile.ZipFile, info: zipfile.ZipInfo
) -> ActivityFile:
    name = f"{archive_name} › {PurePosixPath(info.filename).name}"
    if info.flag_bits & 0x1:
        return ActivityFile(name, error="Die Datei im ZIP ist passwortgeschützt.")
    try:
        with archive.open(info) as file:
            content = _read_limited(file)
    except ImportFileError as error:
        return ActivityFile(name, error=str(error))
    except Exception:
        # zipfile wirft bei defekten Einträgen viele verschiedene Fehler.
        return ActivityFile(name, error="Die Datei im ZIP ist beschädigt.")
    if name.lower().endswith(".gz"):
        return _unpack_gzip(name, content)
    return ActivityFile(name, content)


def _is_activity(path: str) -> bool:
    name = path.lower()
    # "__MACOSX" enthält nur Metadaten, die macOS beim Packen hinzufügt.
    if name.endswith("/") or name.startswith("__macosx/"):
        return False
    return name.removesuffix(".gz").endswith(ACTIVITY_SUFFIXES)


def _read_limited(file: io.BufferedIOBase | gzip.GzipFile) -> bytes:
    content = file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise ImportFileError("Die Datei ist zu groß.")
    return content
