"""创建一个不存在的外部工作目录。不复制项目，不处理原件。"""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/software-copyright-source-material-z/scripts"))
from safe_io import guard

FOLDERS = ["01-原始材料", "02-内部核对", "03-截图", "04-正式交付", "05-历史版本"]


def create(dest, source=None):
    dest = Path(dest).expanduser().resolve()
    guard([dest], roots=[ROOT, source])
    dest.mkdir(parents=True, mode=0o700)
    for folder in FOLDERS:
        (dest / folder).mkdir(mode=0o700)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", help="全新的工作目录")
    parser.add_argument("--source", help="冻结源码目录，提供后禁止在其中写入")
    args = parser.parse_args()
    try:
        print(create(args.dest, args.source))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
