"""校验许可、公开清单、引用与样张，只打包明示许可的路径。"""
import argparse
import hashlib
import io
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("software-copyright-manual-z", "software-copyright-source-material-z")
BINARY = {"examples/manual.pdf", "examples/source.pdf",
          "skills/software-copyright-manual-z/assets/software-copyright-manual-template.docx"}
PREFIX = "software-documentation-skills/"
PRIVATE = re.compile(r"(?i)(?:[a-z]:[\\/]+users[\\/]|/(?:users|home)/[a-z0-9_-]+/|"
                     r"gh[pousr]_[a-z0-9]{30,}|github_pat_[a-z0-9_]{40,}|"
                     r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----\s*[\r\n]+[a-z0-9/+]{16,}|"
                     r"[\w.+-]+@[\w.-]+\.[a-z]{2,})")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def check_binary(name, data):
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(data))
        check(not pdf.is_encrypted and len(pdf.pages) == 1, name + "：只接受单页公开样张")
        check(not pdf.metadata and not pdf.xmp_metadata and not pdf.attachments, name + "：含元数据或附件")
        check(not pdf.pages[0].get("/Annots") and not pdf.root_object.get("/OpenAction"), name + "：含交互内容")
        text = pdf.pages[0].extract_text()
        check("跨日工时核算工具" in re.sub(r"\s", "", text) and not PRIVATE.search(text), name + "：样张内容需复核")
    else:
        with zipfile.ZipFile(io.BytesIO(data)) as doc:
            for item in doc.namelist():
                check(not item.startswith(("word/media/", "word/embeddings/", "word/comments"))
                      and not item.endswith(".bin"), name + "：含附件、批注或宏")
                if item.endswith((".xml", ".rels")):
                    txt = doc.read(item).decode("utf8")
                    check('TargetMode="External"' not in txt and not PRIVATE.search(txt), name+"：存在外部资源或隐私线索")


def collect():
    files = {}
    manifest = (ROOT/"release-files.txt").read_text(encoding="utf8").splitlines()
    check(manifest == sorted(set(manifest)), "公开清单须按路径排序且不得重复")
    for name in manifest:
        rel = PurePosixPath(name)
        check(rel.parts and not rel.is_absolute() and ".." not in rel.parts and ":" not in name and "\\" not in name
              and rel.as_posix() == name and ".git" not in rel.parts, "不安全路径：" + name)
        p = ROOT / name
        check(p.resolve() == p and p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1,
              name + "：缺失或链接文件")
        check(p.stat().st_size <= 2_000_000, name + "：文件过大")
        buf = p.read_bytes()
        if name in BINARY:
            check_binary(name, buf)
        else:
            check(p.suffix in {".txt",".md",".cjs",".py",".yaml",".yml"} or p.name in {"LICENSE",".gitignore",".gitattributes"},
                  name + "：非公开类型")
            text = buf.decode("utf8")
            check(not PRIVATE.search(text), name + "：含个人路径、密钥或联系信息线索")
            if p.suffix == ".py":
                compile(text, name, "exec")
            if p.suffix == ".md":
                for target in re.findall(r"\[[^]\n]*\]\(([^)\s]+)\)", text):
                    if target.startswith(("https://","http://","#")):
                        continue
                    path = (p.parent / target.split("#")[0]).resolve()
                    check(path.is_relative_to(ROOT) and path.relative_to(ROOT).as_posix() in manifest,
                          name + "：未发布的引用 " + target)
        files[name] = buf
    for item in manifest:
        check("!/"+item in files[".gitignore"].decode("utf8").splitlines(), "缺少 Git 公开路径：" + item)
    check(BINARY.issubset(files), "缺少样张或模板")
    for skill in NAMES:
        key = "skills/" + skill + "/"
        check(files[key+"LICENSE"] == files["LICENSE"], skill + "：许可不一致")
        check(("\nname: "+skill+"\n") in files[key+"SKILL.md"].decode().replace("\r\n","\n"), skill+"：名称不一致")
        check(('display_name: "'+skill+'"').encode() in files[key+"agents/openai.yaml"], skill+"：显示名称不一致")
    check(files["skills/"+NAMES[0]+"/scripts/safe_io.py"] == files["skills/"+NAMES[1]+"/scripts/safe_io.py"],
          "两份输出保护逻辑不一致")
    return files


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output",type=Path)
    group.add_argument("--check",action="store_true")
    args=parser.parse_args()
    files=collect()
    print(f"公开清单已核对：{len(files)} 个文件")
    if args.check:
        return
    path=args.output.expanduser().resolve()
    check(not path.is_relative_to(ROOT) and path.suffix.lower() == ".zip", "目标须为仓库外的新 ZIP")
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as archive:
        for name,data in files.items():
            item=zipfile.ZipInfo(PREFIX+name, date_time=(2026,1,1,0,0,0))
            item.create_system=3
            item.external_attr=(stat.S_IFREG | 0o644)<<16
            archive.writestr(item,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(buffer) as archive:
        check(archive.testzip() is None and len(archive.namelist()) == len(files), "ZIP 校验失败")
    with path.open("xb") as target:
        target.write(buffer.getvalue())
    print(path.name, hashlib.sha256(buffer.getvalue()).hexdigest())


if __name__ == "__main__":
    main()
