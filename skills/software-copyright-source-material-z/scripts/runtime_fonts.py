"""定位已有字体，不下载字体或写入系统目录。"""
import os
from pathlib import Path


def resolve_fonts(latin=None, cjk=None):
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    def pick(supplied, candidates, flag):
        for item in [supplied] if supplied else candidates:
            path = Path(item).expanduser()
            if path.is_file():
                return path.resolve()
        raise ValueError("没有找到可用字体。请用 " + flag + " 指定已安装的字体文件。")
    return (pick(latin, [win/"consola.ttf", "/System/Library/Fonts/Menlo.ttc",
                         "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                         "/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf"], "--font-path"),
            pick(cjk, [win/"simsun.ttc", win/"msyh.ttc", win/"msjh.ttc", win/"Deng.ttf", "/System/Library/Fonts/PingFang.ttc",
                       "/System/Library/Fonts/Supplemental/Songti.ttc",
                       "/System/Library/Fonts/STHeiti Light.ttc",
                       "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                       "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"], "--cjk-font-path"))


def load_font(path, size):
    from PIL import ImageFont
    index = 2 if Path(path).name in ("NotoSansCJK-Regular.ttc", "NotoSerifCJK-Regular.ttc") else 0
    return ImageFont.truetype(str(path), size, index=index)
