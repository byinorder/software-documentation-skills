"""只读取环境。缺失条件会逐项列出，不下载依赖。"""
from pathlib import Path
import argparse
import sys
import shutil
import importlib.metadata

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "skills/software-copyright-source-material-z"
sys.path.insert(0, str(SRC / "scripts"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--font-path")
    parser.add_argument("--cjk-font-path")
    args = parser.parse_args()
    failures = []
    print("Python", sys.version.split()[0])
    if sys.version_info < (3, 11):
        failures.append("请使用 Python 3.11 或较新版本")
    for line in (SRC/"requirements.txt").read_text(encoding="utf-8").splitlines():
        if "==" not in line:
            continue
        name, expected = line.strip().split("==")
        try:
            v = importlib.metadata.version(name)
            print(name, v, "" if v == expected else f"本版测试使用 {expected}")
        except importlib.metadata.PackageNotFoundError:
            failures.append("未安装 " + name)
    try:
        import docx, pypdf, pygments
        from runtime_fonts import resolve_fonts, load_font
        from line_review import classify
        if classify("sample.py", ["# comment", "total = 2"]) != ["comment","code"]:
            failures.append("代码行识别未通过")
        for path, sample in zip(resolve_fonts(args.font_path, args.cjk_font_path), ["M0", "中文"]):
            font = load_font(path, 48)
            print("字体", font.getname()[0], path.name)
            if bytes(font.getmask(sample[0])) == bytes(font.getmask(sample[1])):
                failures.append("无法区分测试字符，请检查 " + path.name)
    except (ImportError, ValueError, OSError) as exc:
        failures.append(str(exc))
    print("Node.js 可选：", "已发现" if shutil.which("node") else "未发现")
    print("PDF 导出、真实字体替换与打印效果需在排版软件中另行核对。")
    for error in failures:
        print("需要处理：", error)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
