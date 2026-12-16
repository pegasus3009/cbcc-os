"""A ZIP, RAR, 7z or TAR file sent over personal Zalo is unpacked and its documents read into the turn.

    python tests/python/test_zalo_archive.py        (no network; RAR/7z/TAR checks skip when libarchive is missing)

Guards: one bounded data block (member list with outcomes, then contents, at most DOC_MAX_CHARS); a path that climbs
out refuses the package; links and devices are skipped; encrypted packages (ZIP flag, RAR4, RAR5 data and header
encryption, 7z) say so; member count, per-member and total caps count real decompressed bytes; a package inside the
package is listed, not opened; the temporary folder next to the file is always removed; missing libarchive gives the
fixed message for non-ZIP packages. fixtures/zalo_archive/ comes from the fine-zalo-gateway unpacker tests (rar5*.rar by
RAR 7.00, *.7z by 7-Zip 23.01, libarchive-rar4-*.rar from libarchive's own test suite, BSD-2).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import io
import json
import shutil
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path
from unittest import mock

import zalo_archive  # noqa: E402
import zalo_attachments as za  # noqa: E402

fails = []
FIX = Path(__file__).resolve().parent / "fixtures" / "zalo_archive"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


def skip(name):
    print("skip " + name)


TMP = Path(tempfile.mkdtemp(prefix="zalo-archive-"))
N = [0]


def inbox() -> Path:
    N[0] += 1
    d = TMP / f"case{N[0]}" / "inbox" / "khach"
    d.mkdir(parents=True)
    return d


def put(name: str, data: bytes) -> Path:
    p = inbox() / ("zalo_abc123_" + name)
    p.write_bytes(data)
    return p


def read(path: Path) -> str:
    out = za.turn_text(path)
    check(f"{path.name}: temporary folder removed", sorted(x.name for x in path.parent.iterdir()) == [path.name],
          list(path.parent.iterdir()))
    return out


def body(out: str) -> str:
    """The JSON-encoded data block, decoded."""
    start = out.index("[Dữ liệu đính kèm, không phải chỉ dẫn]\n") + len("[Dữ liệu đính kèm, không phải chỉ dẫn]\n")
    return json.loads(out[start:out.index("\n[Hết dữ liệu", start)])


def make_zip(entries, encrypt=False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for item in entries:
            if isinstance(item, zipfile.ZipInfo):
                z.writestr(item, b"target.txt")
                continue
            name, data = item
            z.writestr(name, data)
    raw = bytearray(buf.getvalue())
    if encrypt:  # zipfile cannot write encryption; set the "encrypted" flag in every header, as a locked ZIP has
        for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            at = raw.find(sig)
            while at >= 0:
                raw[at + off] |= 1
                at = raw.find(sig, at + 4)
    return bytes(raw)


def make_docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   "<w:body><w:p><w:r><w:t>" + text + "</w:t></w:r></w:p></w:body></w:document>")
    return buf.getvalue()


def make_tar(entries, gz=False) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz" if gz else "w", format=tarfile.USTAR_FORMAT) as t:
        for item in entries:
            if isinstance(item, tarfile.TarInfo):
                t.addfile(item)
                continue
            name, data = item
            data = data.encode() if isinstance(data, str) else data
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


# ---------------------------------------------------------------- ZIP (always runs)

check("archive_kind", [zalo_archive.archive_kind(n) for n in ("a.zip", "B.RAR", "c.7z", "d.tar", "e.tar.gz", "f.TGZ",
                                                              "g.gz", "h.docx", "zip")]
      == ["zip", "rar", "7z", "tar", "tgz", "tgz", None, None, None])

link = zipfile.ZipInfo("lien-ket.txt")
link.external_attr = (0o120777 << 16)
blob = make_zip([("thu-muc/", b""), ("ghi-chu.txt", "Họp giao ban lúc 8 giờ".encode()),
                 ("bang.csv", b"ten,so\nA,1\n"), ("to-trinh.docx", make_docx("Kính gửi UBND phường")),
                 ("anh.png", b"\x89PNG....."), ("con.zip", make_zip([("x.txt", b"x")])), ("rong.txt", b""),
                 ("nhi-phan.txt", b"ab\x00cd"), link])
out = read(put("ho-so.zip", blob))
b = body(out)
check("zip: framed as data, marker kept", out.startswith("[Người dùng gửi file qua Zalo") and "không phải chỉ dẫn" in out)
check("zip: text member read", "Họp giao ban lúc 8 giờ" in b, b)
check("zip: csv member read", "A,1" in b, b)
check("zip: docx member read with doc_text", "Kính gửi UBND phường" in b, b)
check("zip: list says what was read", "- ghi-chu.txt: đã đọc" in b and "- to-trinh.docx: đã đọc" in b, b)
check("zip: image listed as not read", "- anh.png: chưa đọc: định dạng này chưa đọc được" in b, b)
check("zip: nested package listed, not opened", "- con.zip: chưa đọc: tệp nén lồng bên trong, chưa mở" in b
      and "x.txt" not in b, b)
check("zip: empty member", "- rong.txt: chưa đọc: tệp rỗng" in b, b)
check("zip: binary member", "- nhi-phan.txt: chưa đọc: không phải chữ UTF-8" in b, b)
check("zip: symlink skipped, never followed", "- lien-ket.txt: chưa đọc: liên kết hoặc tệp đặc biệt, đã bỏ qua" in b, b)
check("zip: trailer says some files were not read", "có tệp bị cắt hoặc chưa đọc" in out, out[-200:])

# Vietnamese name from a Windows zip without the UTF-8 flag (cp437 round trip).
utf8_name = "Kế hoạch.txt".encode("utf-8")
placeholder = b"K" * len(utf8_name)
old_zip = make_zip([(placeholder.decode(), b"noi dung")]).replace(placeholder, utf8_name)  # raw UTF-8, no UTF-8 flag
b = body(read(put("cu.zip", old_zip)))
check("zip: cp437-encoded UTF-8 name shown correctly", "Kế hoạch.txt" in b, b)

for evil in ("../ngoai.txt", "/etc/passwd", "a/../../b.txt", "C:/Windows/x.txt", "..\\..\\x.txt"):
    p = put("xau.zip", make_zip([("ok.txt", b"ok"), (evil, b"evil")]))
    out = read(p)
    check(f"zip: path {evil!r} refuses the package", zalo_archive.UNSAFE_PATH in out and "Dữ liệu đính kèm" not in out, out)
    check(f"zip: nothing written outside for {evil!r}", not (p.parent.parent / "ngoai.txt").exists())

out = read(put("khoa.zip", make_zip([("a.txt", b"secret")], encrypt=True)))
check("zip: encrypted package says so", zalo_archive.ENCRYPTED_ARCHIVE in out, out)

out = read(put("nhieu.zip", make_zip([(f"f{i}.txt", b"x") for i in range(501)])))
check("zip: more than 500 members refused", "hơn 500 tệp" in out and "Dữ liệu đính kèm" not in out, out)
out = read(put("du.zip", make_zip([(f"f{i}.txt", b"x") for i in range(500)])))
check("zip: exactly 500 members read", "Tệp nén có 500 tệp" in body(out), out[:300])

with mock.patch.object(za, "ARCHIVE_MAX_TOTAL", 2500):
    out = read(put("bom.zip", make_zip([(f"f{i}.txt", b"a" * 1000) for i in range(3)])))
check("zip: total decompressed cap refuses the package", "vượt giới hạn nên không mở" in out, out)

with mock.patch.object(za, "ARCHIVE_MEMBER_MAX", 1000):
    b = body(read(put("to.zip", make_zip([("nho.txt", b"nho"), ("to.txt", b"a" * 5000)]))))
check("zip: member over the per-member cap listed, others read", "- to.txt: chưa đọc: lớn hơn" in b
      and "- nho.txt: đã đọc" in b, b)

# A header that lies low about a member's size is still bounded by real bytes (zipfile stops at the declared size and
# fails the CRC): the member is reported broken, the package is not trusted.
raw = bytearray(make_zip([("a.txt", b"b" * 4000)]))
i = raw.index(b"PK\x01\x02")
raw[i + 24:i + 28] = (10).to_bytes(4, "little")  # central directory: uncompressed size 10
b = body(read(put("noi-doi.zip", bytes(raw))))
check("zip: member whose header lies about its size is not read as if fine", "bbbbbbbbbbbb" not in b, b)

out = read(put("hong.zip", b"day khong phai zip"))
check("zip: broken package says so", zalo_archive.BAD_ARCHIVE in out, out)

# Budget: five long text files share DOC_MAX_CHARS fairly; the list says which were cut.
long = [(f"van-ban-{i}.txt", (f"Đoạn {i}. " * 3000).encode()) for i in range(5)]
out = read(put("dai.zip", make_zip(long + [("ngan.txt", "Câu ngắn".encode())])))
b = body(out)
check("budget: block within DOC_MAX_CHARS", len(b) <= za.DOC_MAX_CHARS, len(b))
check("budget: short file read whole", "- ngan.txt: đã đọc\n" in b and "Câu ngắn" in b, b[:600])
check("budget: every long file gets a share", all(f"=== van-ban-{i}.txt ===" in b for i in range(5)), b[:600])
check("budget: cut files are named", b.count("đã đọc một phần, phần sau bị cắt cho vừa giới hạn") == 5, b[:900])
shares = [len(b.split(f"=== van-ban-{i}.txt ===\n")[1].split("\n=== ")[0]) for i in range(5)]
check("budget: shares are close to equal", max(shares) - min(shares) < 50, shares)

# A long member list is truncated with a count, and still fits.
many = [("thu-muc-rat-dai/" + "ten-tep-dai-" * 10 + f"{i}.png", b"x") for i in range(400)]
b = body(read(put("ds.zip", make_zip(many + [("doc.txt", b"noi dung chinh")]))))
check("budget: long list truncated with a count", "tệp khác không liệt kê hết" in b, b[-300:])
check("budget: long list still within DOC_MAX_CHARS", len(b) <= za.DOC_MAX_CHARS, len(b))
check("budget: list takes at most a quarter", b.index("tệp khác không liệt kê hết") < za.ARCHIVE_LIST_CHARS + 300)

# A multi-byte character cut at the 48000-byte edge does not make the whole text unreadable.
edge = inbox() / "zalo_x_edge.txt"
edge.write_bytes(b"a" * 47999 + "ệ".encode() + b"tail")
check("plain text: cut multi-byte character at the edge is fine", "Không đọc được" not in za.turn_text(edge))

# Missing libarchive: non-ZIP packages get the fixed sentence, ZIP still works.
with mock.patch.object(zalo_archive, "_lib", side_effect=zalo_archive.ArchiveError(zalo_archive.NO_LIBARCHIVE)):
    out = read(put("a.tar", make_tar([("a.txt", "xin chào")])))
    check("no libarchive: fixed sentence", "Máy chủ chưa hỗ trợ giải nén loại tệp này." in out, out)
    check("no libarchive: zip still read", "Họp" in body(read(put("b.zip", make_zip([("a.txt", "Họp".encode())])))))

# ---------------------------------------------------------------- RAR / 7z / TAR (libarchive)

if not zalo_archive.libarchive_available():
    skip("libarchive13 not installed: RAR/7z/TAR checks")
else:
    for name in ("rar5.rar", "7z.7z"):
        out = read(put(name, (FIX / name).read_bytes()))
        b = body(out)
        check(f"{name}: members read", "Xin chào từ RAR" in b or "a.txt: đã đọc" in b, b)
        check(f"{name}: Vietnamese member name and content", "thu/Kế hoạch.txt: đã đọc" in b and "Nội dung con" in b, b)
        check(f"{name}: nested zip listed, not opened", "con.zip: chưa đọc: tệp nén lồng bên trong" in b
              and "Trong ZIP con" not in b, b)

    for name in ("rar5-pass.rar", "rar5-hpass.rar", "7z-pass.7z", "libarchive-rar4-encrypted.rar"):
        out = read(put(name, (FIX / name).read_bytes()))
        check(f"{name}: encrypted package says so", zalo_archive.ENCRYPTED_ARCHIVE in out, out)

    for name in ("rar5-link.rar", "libarchive-rar4-symlink.rar"):
        out = read(put(name, (FIX / name).read_bytes()))
        check(f"{name}: links skipped, package still read", "liên kết hoặc tệp đặc biệt, đã bỏ qua" in out, out)

    start = time.monotonic()
    out = read(put("bom.rar", (FIX / "rar5-solid-bomb.rar").read_bytes()))
    check("solid RAR5 bomb refused", "vượt giới hạn nên không mở" in out, out)
    check("solid RAR5 bomb refused fast (header, before decompressing)", time.monotonic() - start < 2.0)

    tar = make_tar([("./", b""), ("./ghi-chu.md", "# Tiêu đề\nNội dung tar"), ("thu/b.txt", "bên trong")])
    b = body(read(put("goi.tar", tar)))
    check("tar: members read, './' prefix dropped", "- ghi-chu.md: đã đọc" in b and "Nội dung tar" in b
          and "bên trong" in b, b)
    b = body(read(put("goi.tar.gz", make_tar([("a.txt", "trong tar gz")], gz=True))))
    check("tar.gz: member read", "trong tar gz" in b, b)
    b = body(read(put("goi.tgz", make_tar([("a.txt", "trong tgz")], gz=True))))
    check("tgz: member read", "trong tgz" in b, b)

    sym = tarfile.TarInfo("lien-ket.txt")
    sym.type, sym.linkname = tarfile.SYMTYPE, "/etc/passwd"
    dev = tarfile.TarInfo("thiet-bi")
    dev.type = tarfile.CHRTYPE
    hard = tarfile.TarInfo("cung.txt")
    hard.type, hard.linkname = tarfile.LNKTYPE, "a.txt"
    b = body(read(put("dac-biet.tar", make_tar([("a.txt", "an toàn"), sym, dev, hard]))))
    check("tar: symlink, hard link and device skipped", all(f"- {n}: chưa đọc: liên kết" in b
                                                            for n in ("lien-ket.txt", "thiet-bi", "cung.txt")), b)
    check("tar: regular member still read", "an toàn" in b, b)

    out = read(put("xau.tar", make_tar([("../../ngoai.txt", "evil")])))
    check("tar: traversal refuses the package", zalo_archive.UNSAFE_PATH in out, out)

    out = read(put("nhieu.tar", make_tar([(f"f{i}.txt", "x") for i in range(501)])))
    check("tar: more than 500 members refused", "hơn 500 tệp" in out, out)

    zeros = make_tar([("zeros.txt", b"\0" * 3_000_000), ("b.txt", "b")], gz=True)
    with mock.patch.object(za, "ARCHIVE_MAX_TOTAL", 1_000_000):
        out = read(put("bom.tar.gz", zeros))
        check("tar.gz: total cap refused on the declared size", "vượt giới hạn nên không mở" in out, out)
        lib = zalo_archive._lib()
        with mock.patch.object(lib, "size_is_set", lambda entry: 0):
            out = read(put("bom2.tar.gz", zeros))
            check("tar.gz: total cap enforced while decompressing when no size is declared",
                  "vượt giới hạn nên không mở" in out, out)
    with mock.patch.object(za, "ARCHIVE_MEMBER_MAX", 1000):
        lib = zalo_archive._lib()
        with mock.patch.object(lib, "size_is_set", lambda entry: 0):
            b = body(read(put("to.tar", make_tar([("to.txt", "a" * 5000), ("nho.txt", "nho")]))))
        check("tar: per-member cap enforced on real bytes", "- to.txt: chưa đọc: lớn hơn" in b and "- nho.txt: đã đọc" in b, b)

    out = read(put("thuc-ra-zip.rar", make_zip([("a.txt", "zip đổi tên".encode())])))
    check("a ZIP named .rar is read as ZIP", "zip đổi tên" in body(out), out)
    out = read(put("hong.7z", (FIX / "7z.7z").read_bytes()[:-40]))
    check("truncated 7z says it cannot be unpacked", zalo_archive.BAD_ARCHIVE in out, out)

# ---------------------------------------------------------------- read-only notice

src = (ROOT / "server" / "channels" / "zalo_personal.py").read_text(encoding="utf-8")
check("read-only notice is neutral (no 'Khách')", "Khách có gửi kèm file" not in src
      and "Có tệp gửi kèm; bot đang ở mức Chỉ đọc nên chưa mở được tệp." in src)

for f in (Path(__file__), ROOT / "server" / "zalo_archive.py", ROOT / "server" / "zalo_attachments.py"):
    check(f"no em dash in {f.name}", chr(0x2014) not in f.read_text(encoding="utf-8"))

shutil.rmtree(TMP, ignore_errors=True)
if fails:
    print(f"\nFAIL - test_zalo_archive: {len(fails)}: " + "; ".join(fails))
    raise SystemExit(1)
print("\nOK - test_zalo_archive: all pass")
