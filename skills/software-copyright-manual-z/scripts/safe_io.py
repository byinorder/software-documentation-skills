"""各 skill 单独分发；在写入前检查整批输出路径。"""
from pathlib import Path


def guard(outputs, inputs=(), roots=()):
    inputs = {Path(p).expanduser().resolve() for p in inputs if p}
    roots = [Path(p).expanduser().resolve() for p in roots if p]
    used = set()
    for raw in outputs:
        if not raw:
            continue
        item = Path(raw).expanduser()
        target = item.resolve()
        if target in inputs or target in used:
            raise ValueError("输出不能与输入或其他报告同名：" + target.name)
        if item.is_symlink() or target.exists():
            raise ValueError("该文件已存在，请选用新文件名或新工作目录：" + target.name)
        if any(target.is_relative_to(root) for root in roots):
            raise ValueError("输出会污染冻结源码，请使用独立工作目录")
        for parent in target.parents:
            if ((parent / ".git").exists() or (parent / "SKILL.md").exists()
                    or (parent / "skills/software-copyright-manual-z/SKILL.md").is_file()
                    or (parent / "skills/software-copyright-source-material-z/SKILL.md").is_file()):
                raise ValueError("材料须保存在 Git 仓库及 skill 目录之外")
        used.add(target)


def check_outputs(*args):
    try:
        guard(*args)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
