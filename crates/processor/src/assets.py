"""Read a single gallery page. No thumbnail cache or writes to Krita's database."""
import base64
from collections import Counter, deque, namedtuple
from contextlib import closing
import hashlib
from itertools import islice
import json
from pathlib import Path
import re
import sqlite3
from zipfile import BadZipFile, ZipFile
import zlib
from xml.etree import ElementTree as ET

TYPES = {"paintoppresets": "预设", "brushes": "笔尖", "patterns": "纹理", "palettes": "调色板",
         "gradients": "渐变", "workspaces": "工作区", "windowlayouts": "窗口布局", "symbols": "符号",
         "gamutmasks": "色域蒙版", "seexpr_scripts": "生成器"}
PAGE = 18
MAX_SIZE = 4 << 20
Asset = namedtuple("Asset", "rid name filename kind source tags digest pack has_preview")


def parameters(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {}
    offset = 8
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset:offset+4], "big")
        kind = data[offset+4:offset+8]
        chunk = data[offset+8:offset+8+length]
        offset += length + 12
        if kind not in (b"tEXt", b"zTXt", b"iTXt") or not chunk.startswith(b"preset\0"):
            continue
        text = chunk[7:]
        if kind == b"iTXt":
            compressed = text[:1] == b"\x01"
            text = text[2:].split(b"\0", 2)[-1]
        else:
            compressed = kind == b"zTXt"
            if compressed:
                text = text[1:]
        if compressed:
            decoder = zlib.decompressobj()
            text = decoder.decompress(text, MAX_SIZE + 1)
            if not decoder.eof:
                return {}
        if len(text) > MAX_SIZE or b"<!ENTITY" in text or b"\0" in text:
            return {}
        # Legacy presets store binary pattern hashes inside CDATA. Mark invalid XML
        # bytes so those values fail the scalar filter without losing other settings.
        preset = ET.fromstring(re.sub(rb"[\x01-\x08\x0b\x0c\x0e-\x1f]", b"\xef\xbf\xbd", text))
        result = {"引擎": preset.get("paintopid", "?")}
        for node in preset.iter("param"):
            value = (node.text or "").strip()
            key = node.get("name", "")
            if key and len(key) <= 65 and re.fullmatch(r"[-+\w., ]{1,40}", value):
                result[key] = value
                if len(result) >= 180:
                    break
        return result
    return {}


def preset_info(root, pack, filename, digest, plain):
    if not filename.lower().endswith(".kpp") or not re.fullmatch(r"[^/\\:]+", filename):
        return {}
    try:
        if pack:
            # Krita indexes bundles recursively and stores their path relative
            # to the resource directory. Accept those paths without following
            # links or allowing a component to escape the resource directory.
            if not isinstance(pack, str) or not plain(root):
                return {}
            parts = pack.split("/")
            if (not re.fullmatch(r"[^/\\:]+\.bundle", parts[-1], re.I)
                    or any(not part or part != part.rstrip(" .") or not re.fullmatch(r"[^/\\:]+", part)
                           for part in parts)):
                return {}
            path = root
            for part in parts:
                path /= part
                if not plain(path):
                    return {}
            if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
                return {}
            with ZipFile(path) as z:
                member = z.getinfo("paintoppresets/" + filename)
                if member.file_size > MAX_SIZE:
                    return {}
                data = z.read(member)
        else:
            path = root/"paintoppresets"/filename
            if not plain(path.parent) or not plain(path) or path.stat().st_size > MAX_SIZE:
                return {}
            data = path.read_bytes()
        if hashlib.md5(data, usedforsecurity=False).hexdigest() == digest:
            return parameters(data)
    except (ET.ParseError, LookupError, OSError, BadZipFile, zlib.error, ValueError, RuntimeError):
        pass
    return {}


def interleave(groups):
    active = deque(map(iter, groups))
    while active:
        group = active.popleft()
        item = next(group, None)
        if item is not None:
            yield item
            active.append(group)


def discover(assets):
    # Rotate sources within each type. Check actual thumbnail bytes only on the requested page.
    tiers = {True: {}, False: {}}
    for item in assets:
        tiers[item.has_preview].setdefault(item.kind, {}).setdefault(item.source, []).append(item)
    featured, rest = [], []
    for kinds in tiers.values():
        presets = interleave(kinds.pop("paintoppresets", {}).values())
        featured.extend(islice(presets, 3 - len(featured)))
        others = [interleave(sources.values()) for sources in kinds.values()]
        if len(others) == 1 and len(rest) < 2:
            rest.extend(islice(others[0], 2 - len(rest)))
        rest.extend(interleave([*others, presets]))
    for i, item in enumerate(featured):
        rest.insert(2 * i, item)
    return rest


def preview(db, rid):
    pic, = db.execute("""SELECT thumbnail FROM resources WHERE id=? AND typeof(thumbnail)='blob'
                         AND length(thumbnail) BETWEEN 57 AND 1048576""", (rid,)).fetchone() or (None,)
    if not (pic and pic.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            and all(0 < int.from_bytes(pic[i:i+4], "big") <= 2048 for i in (16, 20))
            and pic.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
        return ""
    # Reject corrupt chunks before handing them to the UI, without decoding the image twice.
    offset = 8
    has_pixels = False
    while offset < len(pic):
        end = offset + 8 + int.from_bytes(pic[offset:offset+4], "big")
        if end + 4 > len(pic) or zlib.crc32(pic[offset+4:end]) != int.from_bytes(pic[end:end+4], "big"):
            return ""
        if pic[offset+4:offset+8] == b"IDAT" and end > offset + 8:
            has_pixels = True
        offset = end + 4
    return base64.b64encode(pic).decode() if has_pixels else ""


def decode_text(value):
    try:
        return value.decode()
    except UnicodeDecodeError:
        return value  # Reject invalid text like a BLOB, without changing path or identity.


def page(root, request, plain):
    path = root/"resourcecache.sqlite"
    if not plain(root) or not plain(path) or not path.is_file():
        raise ValueError("请先启动 Krita 建立本机资源索引。")
    with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
        db.text_factory = decode_text
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        tags, spelling = {}, {}
        for rid, name in db.execute("""SELECT rt.resource_id,t.name FROM resource_tags rt
                JOIN tags t ON t.id=rt.tag_id WHERE rt.active=1 AND t.active=1 ORDER BY t.name"""):
            if isinstance(name, str) and (name := name.strip()) and not re.search(r"[\x00-\x1f]", name):
                label = name.casefold()
                tags.setdefault(rid, {})[label] = spelling.setdefault(label, name)
        found, sources = {}, {}
        sort = request.get("sort", "name")
        selected = request.get("kind") or ""
        words = (request.get("query") or "").casefold().split()
        tag = (request.get("tag") or "").strip().casefold()
        origin = (request.get("source") or "").casefold()
        favorites = set(request.get("favorites", []))
        for rid, kind, name, filename, digest, pack, has_preview in db.execute("""
                SELECT r.id,t.name,r.name,r.filename,r.md5sum,s.location,
                    CASE WHEN ? THEN typeof(r.thumbnail)='blob' AND length(r.thumbnail) BETWEEN 57 AND 1048576 END
                FROM resources r
                JOIN resource_types t ON t.id=r.resource_type_id JOIN storages s ON s.id=r.storage_id
                WHERE r.status=1 AND s.active=1 AND r.temporary=0 AND (?='' OR t.name=?)
                ORDER BY r.name COLLATE NOCASE,r.id""", (sort == "discover", selected, selected)):
            if not (kind in TYPES and isinstance(rid, int) and isinstance(digest, str) and digest
                    and isinstance(filename, str) and isinstance(name, str)
                    and (pack is None or isinstance(pack, str))):
                continue
            key = f"{kind}/{digest}"
            if request.get("starred") and key not in favorites:
                continue
            labels = tags.get(rid, {})
            if tag and tag not in labels:
                continue
            if pack not in sources:
                sources[pack] = Path(pack or "").name or "本地资源"
            source = sources[pack]
            if origin and source.casefold() != origin:
                continue
            if words:
                haystack = " ".join([kind, TYPES[kind], name, filename, source, " · ".join(labels)]).casefold()
                if not all(word in haystack for word in words):
                    continue
            previous = found.get(key)
            if previous:
                previous.tags.update(labels)
                if not ((sort == "recent" and rid > previous.rid)
                        or (has_preview and not previous.has_preview)):
                    continue
                labels = previous.tags
            found[key] = Asset(rid, name, filename, kind, source, labels, digest, pack, has_preview)
        counts = Counter(label for asset in found.values() for label in asset.tags.values())
        popular = sorted(counts, key=lambda label: (-counts[label], label.casefold()))[:8]
        assets = found.values()
        if sort == "recent":
            assets = sorted(assets, key=lambda item: -item.rid)
        elif sort == "source":
            assets = sorted(assets, key=lambda item: item.source.casefold())
        elif sort == "discover":
            assets = discover(assets)
        start = max(0, min(request.get("page", 0), max(0, (len(found)-1)//PAGE))) * PAGE
        rows = []
        for item in islice(assets, start, start + PAGE):
            rid, name, filename, kind, source, labels, digest, pack, _ = item
            rows.append(dict(name=name, kind=kind, source=source, status="indexed", pin=digest, url="",
                             version="", filename=filename, labels=" · ".join(labels.values()), category=TYPES[kind],
                             preview=preview(db, rid),
                             params=preset_info(root, pack, filename, digest, plain) if kind == "paintoppresets" else {}))
    return dict(rows=rows, tags=popular, total=len(found), page=start//PAGE, pages=(len(found)+PAGE-1)//PAGE,
                running=False, repair=False, release="")


if __name__ == "__main__":
    import runpy
    import sys
    manage = runpy.run_path(str(Path(__file__).with_name("management.py")))
    root, rc = manage["paths"]()
    manage["settings"](root, rc)
    print(json.dumps(page(root, json.load(sys.stdin), manage["plain"])))
