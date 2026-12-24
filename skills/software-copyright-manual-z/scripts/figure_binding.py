"""核对图题相邻的内嵌图片与登记原图，保留无法判断的状态。"""
import hashlib
import posixpath
import re
from collections import defaultdict
from io import BytesIO
from xml.etree import ElementTree as ET

from audit_manual_docx import A, R, REL, W, Image


def fingerprint(raw):
    item = {"sha256": hashlib.sha256(raw).hexdigest()}
    if Image:
        try:
            with Image.open(BytesIO(raw)) as im:
                if im.width * im.height > 40_000_000:
                    return item
                item["size"] = list(im.size)
                item["pixels"] = hashlib.sha256(im.convert("RGBA").tobytes()).hexdigest()
                grey = im.convert("L").resize((9, 8))
                item["dhash"] = sum((grey.getpixel((x,y)) > grey.getpixel((x+1,y))) << (y*8+x)
                                    for y in range(8) for x in range(8))
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
    return item


def embedded_at_captions(archive, paragraphs, texts):
    relfile = "word/_rels/document.xml.rels"
    if relfile not in archive.namelist():
        return {}
    rels = {r.get("Id"): r.get("Target", "") for r in ET.fromstring(archive.read(relfile)).findall(REL+"Relationship")
            if r.get("TargetMode") != "External"}
    pictures = {}
    for i, p in enumerate(paragraphs):
        blips = p.findall(".//"+A+"blip")
        if not blips:
            continue
        pictures[i] = None
        if len(blips) != 1 or p.find(".//"+A+"srcRect") is not None or p.find(".//"+W+"object") is not None:
            continue
        target = rels.get(blips[0].get(R+"embed"), "")
        key = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "word/"+target)
        if key.startswith("word/media/") and key in archive.namelist() and archive.getinfo(key).file_size < 50000000:
            pictures[i] = fingerprint(archive.read(key))
    captions = defaultdict(list)
    for i, text in enumerate(texts):
        m = re.match(r"^图\s*(\d+)(?:[-－](\d+))?\s+", text)
        if not m:
            continue
        name = "图"+m[1]+("-"+m[2] if m[2] else "")
        row = {}
        for direction, position in ((-1,"below"), (1,"above")):
            j = i + direction
            while 0 <= j < len(texts) and not texts[j].strip() and j not in pictures:
                j += direction
            if j in pictures and pictures[j]:
                row[position] = (j, pictures[j])
        captions[name].append(row)
    return captions


def bind_figures(entries, captions, issue):
    used, previous, results, notes = {}, {}, [], []
    for record, path in entries:
        figure = record["figure"]
        source = fingerprint(path.read_bytes())
        row = {"figure": figure, "source_sha256": source["sha256"], "status": "unverified"}
        results.append(row)
        if record.get("sha256", source["sha256"]) != source["sha256"]:
            issue(figure, "登记原图哈希不符，重新核对版本")
        matches = captions.get(figure, [])
        hit = matches[0].get(record.get("caption_position", "below")) if len(matches) == 1 else None
        if not hit:
            issue(figure, "图题与内嵌图片不能唯一对应，需核对复杂布局、裁剪或图题位置")
            continue
        idx, embedded = hit
        row["embedded_sha256"] = embedded["sha256"]
        if idx in used:
            issue(figure, "同一嵌入位置已被另一图题占用："+used[idx])
            continue
        used[idx] = figure
        if source["sha256"] == embedded["sha256"]:
            row["status"] = "byte_match"
        elif source.get("pixels") and source["pixels"] == embedded.get("pixels") and source["size"] == embedded["size"]:
            row["status"] = "pixel_match"
        else:
            issue(figure, "嵌入图与登记原图不一致，核查错图或压缩，不沿用原图验收")
        for name, other in previous.items():
            if other["sha256"] == source["sha256"]:
                notes.append(f"{figure}与{name}使用相同原图，确认复用理由")
            elif "dhash" in other and "dhash" in source and (other["dhash"] ^ source["dhash"]).bit_count() <= 3:
                notes.append(f"{figure}与{name}构图相近，核对业务对象、状态和数值差别")
        previous[figure] = source
    return results, notes
