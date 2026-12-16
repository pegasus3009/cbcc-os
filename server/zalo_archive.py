"""Unpack a ZIP, RAR (RAR4, RAR5), 7z, TAR or TAR.GZ file a Zalo user sent, so its documents can be read.

Never executes anything. Ported from the reviewed fine-zalo-gateway `unpack.py` (libarchive through ctypes) with the same
safety properties:
  - a member path that climbs out (`..`, absolute, drive letter) refuses the whole package;
  - symlinks, hard links, devices, FIFOs and sockets are skipped, never written;
  - an encrypted package (ZIP flag, libarchive's flag, RAR5 data or header encryption read from the headers, which
    libarchive 3.6/3.7 does not report) refuses the package with a clear message;
  - member count, per-member size and total decompressed size are capped, and the size caps count the bytes really
    decompressed (headers are only used to fail early, never trusted);
  - a package inside the package is listed, not opened.
Members are written as `dest/<number><suffix>`: a name inside the package is never used as a disk path.
Only ZIP goes through the standard library; RAR/7z/TAR need libarchive13 (Dockerfile), loaded on first use, and only
the format recognised from the first bytes is enabled (never "all": the mtree format can read files on disk).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import stat
import sys
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable, Optional

CHUNK = 1024 * 1024
MIB = 1024 * 1024

BAD_ARCHIVE = "Không giải nén được tệp nén này (tệp hỏng hoặc định dạng không hỗ trợ)."
ENCRYPTED_ARCHIVE = "Tệp nén có mật khẩu nên không mở được; cần bản không đặt mật khẩu."
NO_LIBARCHIVE = "Máy chủ chưa hỗ trợ giải nén loại tệp này."
UNSAFE_PATH = "Tệp nén có đường dẫn không an toàn (trỏ ra ngoài thư mục) nên không mở."

NOTE_LINK = "liên kết hoặc tệp đặc biệt, đã bỏ qua"
NOTE_NESTED = "tệp nén lồng bên trong, chưa mở"
NOTE_FORMAT = "định dạng này chưa đọc được"
NOTE_EMPTY = "tệp rỗng"
NOTE_BROKEN = "dữ liệu hỏng, không đọc được"


class ArchiveError(Exception):
    """The whole package cannot be read. `str(error)` is a Vietnamese sentence safe to show."""


@dataclass
class Member:
    path: str                  # name inside the package (display only)
    file: Optional[Path]       # extracted copy, None when not extracted
    size: int
    note: str = ""             # why it was not extracted


def archive_kind(name: str) -> Optional[str]:
    """"zip", "rar", "7z", "tar", "tgz" (.tar.gz/.tgz) from a file name, or None. A lone .gz is not a package."""
    low = (name or "").lower()
    if low.endswith((".tar.gz", ".tgz")):
        return "tgz"
    for ext in ("zip", "rar", "7z", "tar"):
        if low.endswith("." + ext):
            return ext
    return None


def note_too_big(cap: int) -> str:
    return f"lớn hơn {cap // MIB}MB, chưa đọc"


def too_many(cap: int) -> str:
    return f"Tệp nén có hơn {cap} tệp, vượt giới hạn {cap} tệp nên không mở."


def too_large(cap: int) -> str:
    return f"Tệp nén giải ra lớn hơn {cap // MIB} MB, vượt giới hạn nên không mở."


class _State:
    def __init__(self, dest: Path, want, max_total: int, max_members: int, member_cap: int):
        self.dest, self.want = dest, want
        self.max_total, self.max_members, self.member_cap = max_total, max_members, member_cap
        self.total = self.count = self.index = 0
        self.members: list = []

    def add(self, n: int) -> None:
        """Count decompressed bytes; over the total cap refuses the package."""
        self.total += n
        if self.total > self.max_total:
            raise ArchiveError(too_large(self.max_total))

    def one_more(self) -> None:
        self.count += 1
        if self.count > self.max_members:
            raise ArchiveError(too_many(self.max_members))

    def target(self, base: str) -> Path:
        self.index += 1
        return self.dest / (str(self.index) + PurePosixPath(base).suffix.lower())


def _clean_name(name: str) -> str:
    """Normalised member path; a path that could leave the folder refuses the whole package."""
    name = unicodedata.normalize("NFC", str(name)).replace("\\", "/")
    while name.startswith("./") and len(name) > 2:
        name = name[2:]  # "tar czf x.tgz ." writes a harmless "./" prefix
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if (not parts or name.startswith("/") or "\x00" in name or ".." in parts
            or (len(parts[0]) >= 2 and parts[0][1] == ":")):
        raise ArchiveError(UNSAFE_PATH)
    return "/".join(parts)


def _decision(base: str, state: _State) -> str:
    """"" to extract, otherwise the note saying why not."""
    if archive_kind(base):
        return NOTE_NESTED
    if not state.want(base):
        return NOTE_FORMAT
    return ""


# ---------------------------------------------------------------- ZIP (standard library)

def _zip_name(entry: zipfile.ZipInfo) -> str:
    """UTF-8 flag set: zipfile already decoded it. Otherwise try cp437 -> utf-8 (Vietnamese Windows zips)."""
    name = entry.orig_filename
    if not entry.flag_bits & 0x800:
        try:
            name = name.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return name


def _walk_zip(source: Path, state: _State) -> None:
    try:
        archive = zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError, ValueError, EOFError):
        raise ArchiveError(BAD_ARCHIVE) from None
    with archive:
        entries = archive.infolist()
        names = {}
        # Check the whole package before writing a byte.
        for entry in entries:
            names[id(entry)] = _clean_name(_zip_name(entry))
            if entry.is_dir():
                continue
            state.one_more()
            if entry.flag_bits & 1:
                raise ArchiveError(ENCRYPTED_ARCHIVE)
        for entry in entries:
            if entry.is_dir():
                continue
            name = names[id(entry)]
            base = PurePosixPath(name).name
            mode = entry.external_attr >> 16
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                state.members.append(Member(name, None, 0, NOTE_LINK))
                continue
            note = _decision(base, state)
            if not note and entry.file_size == 0:
                note = NOTE_EMPTY
            if not note and entry.file_size > state.member_cap:
                note = note_too_big(state.member_cap)
            if note:
                state.members.append(Member(name, None, 0, note))
                continue
            target = state.target(base)
            written, note = 0, ""
            try:
                with archive.open(entry) as src, open(target, "xb") as out:
                    while True:
                        block = src.read(CHUNK)
                        if not block:
                            break
                        written += len(block)
                        state.add(len(block))
                        if written > state.member_cap:
                            note = note_too_big(state.member_cap)
                            break
                        out.write(block)
            except ArchiveError:
                raise
            except Exception:  # bad CRC, zlib/lzma/bz2 errors, unsupported method: one bad member, not the package
                note = NOTE_BROKEN
            if note or not written:
                target.unlink(missing_ok=True)
                state.members.append(Member(name, None, 0, note or NOTE_EMPTY))
            else:
                state.members.append(Member(name, target, written))


# ---------------------------------------------------------------- RAR / 7z / TAR (libarchive)

ARCHIVE_EOF, ARCHIVE_OK, ARCHIVE_WARN = 1, 0, -20
RAR5_SIGNATURE = b"Rar!\x1a\x07\x01\x00"
_LIB = None


def _sniff(head: bytes):
    """(libarchive format, filter) from the first bytes; None when not RAR/7z/TAR/TAR.GZ."""
    if head.startswith(RAR5_SIGNATURE):
        return "rar5", "none"
    if head.startswith(b"Rar!\x1a\x07\x00"):
        return "rar", "none"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7zip", "none"
    if head.startswith(b"\x1f\x8b"):
        return "tar", "gzip"
    if head[257:262] == b"ustar":
        return "tar", "none"
    return None


def _vint(buf: bytes, pos: int):
    """RAR5 variable-length integer (7 bits a byte, high bit = more), at most 10 bytes. Returns (value, next pos)."""
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(buf):
            raise ValueError("vint")
        byte = buf[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
    raise ValueError("vint")


def _rar5_encrypted(path: Path) -> bool:
    """True when the RAR5 headers show a password: a header-encryption block (type 4, -hp) or a file/service extra
    record of type 0x01 (-p, WinRAR's default). libarchive 3.6/3.7 skips that record and does not report encryption.
    Reads headers only and seeks over data. A broken header returns False and libarchive reports it."""
    try:
        with open(path, "rb") as handle:
            if handle.read(8) != RAR5_SIGNATURE:
                return False
            while True:
                head = handle.read(7)  # CRC32 (4 bytes) + header size (vint, at most 3 bytes)
                if len(head) < 5:
                    return False
                size, pos = _vint(head, 4)
                if size <= 0 or size > 2 * MIB or pos > 7:
                    return False
                handle.seek(pos - len(head), os.SEEK_CUR)
                data = handle.read(size)
                if len(data) < size:
                    return False
                htype, at = _vint(data, 0)
                flags, at = _vint(data, at)
                extra = data_size = 0
                if flags & 0x01:
                    extra, at = _vint(data, at)
                if flags & 0x02:
                    data_size, at = _vint(data, at)
                if htype == 4:
                    return True
                if htype == 5:
                    return False
                if htype in (2, 3) and 0 < extra <= size:
                    area, at = data[size - extra:], 0
                    while at < len(area):
                        record, body = _vint(area, at)
                        if record == 0:
                            break
                        if _vint(area, body)[0] == 0x01:
                            return True
                        at = body + record
                handle.seek(data_size, os.SEEK_CUR)
    except (OSError, ValueError):
        return False


class _Lib:
    """Minimal ctypes declarations for libarchive.so.13 (Debian 3.6/3.7): no Python binding package needed."""

    def __init__(self):
        lib = ctypes.CDLL(ctypes.util.find_library("archive") or "libarchive.so.13")
        P, I, S = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p

        def fn(name, args, res):
            f = getattr(lib, "archive_" + name)
            f.argtypes, f.restype = args, res
            return f
        self.read_new = fn("read_new", [], P)
        self.read_free = fn("read_free", [P], I)
        self.formats = {n: fn("read_support_format_" + n, [P], I) for n in ("rar", "rar5", "7zip", "tar")}
        self.filters = {n: fn("read_support_filter_" + n, [P], I) for n in ("none", "gzip")}
        self.open = fn("read_open_filename", [P, S, ctypes.c_size_t], I)
        self.next_header = fn("read_next_header2", [P, P], I)
        self.read_data = fn("read_data", [P, P, ctypes.c_size_t], ctypes.c_ssize_t)
        self.error_string = fn("error_string", [P], S)
        self.entry_new = fn("entry_new", [], P)
        self.entry_free = fn("entry_free", [P], None)
        self.pathname_utf8 = fn("entry_pathname_utf8", [P], S)
        self.pathname = fn("entry_pathname", [P], S)
        self.size = fn("entry_size", [P], ctypes.c_int64)
        self.size_is_set = fn("entry_size_is_set", [P], I)
        self.filetype = fn("entry_filetype", [P], ctypes.c_uint)
        self.hardlink = fn("entry_hardlink", [P], S)
        self.symlink = fn("entry_symlink", [P], S)
        self.is_encrypted = fn("entry_is_encrypted", [P], I)


def _lib() -> _Lib:
    global _LIB
    if _LIB is None:
        try:
            _LIB = _Lib()
        except (OSError, AttributeError) as error:
            # A server install problem, not a broken or locked file: say so to the operator.
            print(f"[zalo_archive] cannot load libarchive13 (needed for RAR/7z/TAR): {error}", file=sys.stderr, flush=True)
            raise ArchiveError(NO_LIBARCHIVE) from None
    return _LIB


def libarchive_available() -> bool:
    try:
        _lib()
        return True
    except ArchiveError:
        return False


class _Reader:
    """One sequential pass over a package with libarchive; every library error becomes ArchiveError."""

    def __init__(self, source: Path, plan):
        self.lib = lib = _lib()
        self.archive = self.entry = None
        try:
            self.archive = lib.read_new()
            self.entry = lib.entry_new()
            if not self.archive or not self.entry:
                raise ArchiveError(BAD_ARCHIVE)
            fmt, flt = plan
            self._check(lib.filters[flt](self.archive))
            self._check(lib.formats[fmt](self.archive))
            self._check(lib.open(self.archive, os.fsencode(str(source)), 65536))
        except BaseException:
            self.close()
            raise

    def _fail(self):
        message = (self.lib.error_string(self.archive) or b"").decode("utf-8", "replace").lower()
        if "encrypt" in message or "passphrase" in message or "password" in message:
            raise ArchiveError(ENCRYPTED_ARCHIVE)
        raise ArchiveError(BAD_ARCHIVE)

    def _check(self, code):
        if code < ARCHIVE_WARN:
            self._fail()
        return code

    def entries(self):
        """Yield (name, declared size or None, kind) per entry; kind is "dir", "file" or "unsafe"."""
        lib = self.lib
        while True:
            code = lib.next_header(self.archive, self.entry)
            if code == ARCHIVE_EOF:
                return
            if code not in (ARCHIVE_OK, ARCHIVE_WARN):  # ARCHIVE_RETRY too: no guessing, treat as broken
                self._fail()
            if lib.is_encrypted(self.entry) > 0:
                raise ArchiveError(ENCRYPTED_ARCHIVE)
            raw = lib.pathname_utf8(self.entry)
            if raw is not None:
                name = raw.decode("utf-8", "replace")
            else:
                raw = lib.pathname(self.entry) or b""
                try:
                    name = raw.decode("utf-8")
                except UnicodeDecodeError:
                    name = raw.decode("cp437")
            ftype = lib.filetype(self.entry) & 0o170000
            if (lib.hardlink(self.entry) is not None or lib.symlink(self.entry) is not None
                    or ftype not in (stat.S_IFREG, stat.S_IFDIR)):
                kind = "unsafe"  # symlink, hard link, device, FIFO, socket
            else:
                kind = "dir" if ftype == stat.S_IFDIR else "file"
            size = lib.size(self.entry) if lib.size_is_set(self.entry) else None
            if size is not None and size < 0:
                raise ArchiveError(BAD_ARCHIVE)
            yield name, size, kind

    def blocks(self):
        buf = ctypes.create_string_buffer(CHUNK)
        while True:
            n = self.lib.read_data(self.archive, buf, CHUNK)
            if n < 0:
                self._fail()  # ARCHIVE_WARN while reading data too: treat as broken
            if n == 0:
                return
            yield ctypes.string_at(buf, n)

    def close(self):
        if getattr(self, "entry", None):
            self.lib.entry_free(self.entry)
            self.entry = None
        if getattr(self, "archive", None):
            self.lib.read_free(self.archive)
            self.archive = None


def _walk_libarchive(source: Path, plan, state: _State) -> None:
    """One pass. Every entry's data is read through `blocks()` (written or drained), never left to next_header to skip,
    so each decompressed byte is counted against the total cap while decompressing (solid RAR, tar.gz)."""
    if plan[0] == "rar5" and _rar5_encrypted(source):
        raise ArchiveError(ENCRYPTED_ARCHIVE)
    reader = _Reader(source, plan)

    def drain():
        for block in reader.blocks():
            state.add(len(block))

    try:
        for raw, size, kind in reader.entries():
            if kind == "dir" and raw.strip("./") == "":
                continue  # tar's root "./"
            name = _clean_name(raw)
            if kind == "dir":
                continue
            state.one_more()
            if size is not None and size + state.total > state.max_total:
                raise ArchiveError(too_large(state.max_total))  # fail early on the header; bytes are still counted
            base = PurePosixPath(name).name
            if kind == "unsafe":
                state.members.append(Member(name, None, 0, NOTE_LINK))
                drain()
                continue
            note = _decision(base, state)
            if not note and size is not None and size > state.member_cap:
                note = note_too_big(state.member_cap)
            if note:
                state.members.append(Member(name, None, 0, note))
                drain()
                continue
            target = state.target(base)
            written, note = 0, ""
            with open(target, "xb") as out:
                for block in reader.blocks():
                    state.add(len(block))
                    if note:
                        continue  # over the member cap: keep counting what libarchive decompresses
                    written += len(block)
                    if written > state.member_cap:
                        note = note_too_big(state.member_cap)
                        continue
                    out.write(block)
            if note or not written:
                target.unlink(missing_ok=True)
                state.members.append(Member(name, None, 0, note or NOTE_EMPTY))
            else:
                state.members.append(Member(name, target, written))
    finally:
        reader.close()


def unpack(src, dest, kind: str, want: Callable[[str], bool], *, max_total: int, max_members: int,
           member_cap: int) -> list:
    """Unpack `src` (kind from `archive_kind`) into the existing folder `dest`; return list[Member] in package order.

    `want(base_name)` says which members are worth extracting (the rest are listed with a note, not written).
    A package that cannot be read at all raises ArchiveError with a sentence to show. The caller removes `dest`."""
    src, dest = Path(src), Path(dest)
    state = _State(dest, want, max_total, max_members, member_cap)
    try:
        with open(src, "rb") as handle:
            head = handle.read(512)
    except OSError:
        raise ArchiveError(BAD_ARCHIVE) from None
    try:
        if kind == "zip" or head.startswith((b"PK\x03\x04", b"PK\x05\x06")):  # a ZIP named .rar/.7z is still a ZIP
            _walk_zip(src, state)
        else:
            plan = _sniff(head)
            if plan is None:
                raise ArchiveError(BAD_ARCHIVE)
            _walk_libarchive(src, plan, state)
    except ArchiveError:
        raise
    except Exception:
        raise ArchiveError(BAD_ARCHIVE) from None
    return state.members
