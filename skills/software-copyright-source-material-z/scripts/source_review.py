"""盘点边界、文件内静态结构和脱敏风险定位，不导入申请项目。"""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

DEFAULT_EXTENSIONS = {
    ".js", ".jsx", ".ts", ".tsx", ".cjs", ".mjs", ".vue", ".svelte",
    ".py", ".java", ".kt", ".go", ".rs", ".c", ".h", ".cpp", ".hpp",
    ".cs", ".php", ".rb", ".swift", ".sql", ".html", ".htm", ".css",
    ".scss", ".less", ".xml", ".xaml", ".r", ".lua", ".dart", ".sh",
    ".ps1", ".bat", ".cmd", ".m", ".scala", ".pl", ".fs", ".proto",
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".ipynb",
    ".ex", ".exs", ".erl", ".hs", ".jl", ".vb", ".vbs", ".pas", ".clj", ".groovy"
}
METADATA = {".git", ".hg", ".svn", "__pycache__", ".pytest_cache"}
DEPENDENCIES = {"node_modules", ".venv", "venv", ".pnpm"}
RESOURCE_SUFFIXES = set(".md .png .jpg .jpeg .gif .pdf .docx .xlsx .pptx .svg .woff .woff2 .ttf .ico .lock .mp4 .webp .zip .pyc .map .exe .dll .so .pdb .csv .wav".split())
EXTRA = set(".mts .cts .astro .qml .gradle .kts .f .f90 .cu .cuh .hh .cc .cxx .mm .plsql .psm1 .asm .aspx .inc .vuex .dart .jsx .jsp .cshtml .razor .graphql .matlab .awk .tcl .prg .bas .v .sv .sol .gd .rsx .rkt .zig".split())


def private_config(name):
    name = name.lower()
    return (name == ".env" or name.startswith(".env.") or name in {
        ".npmrc", ".pypirc", ".netrc", "id_rsa", "id_ed25519", "credentials.json",
        "secrets.json", "secrets.yaml", "secrets.yml"
    } or name.endswith((".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")))


def discover(root, extensions, include_dependencies=False):
    """返回范围、可疑边界和资源摘要。跳过链接，防止扫描越出项目。"""
    candidates, excluded, unknown, resources, blocked = [], [], [], {}, []
    def inaccessible(exc):
        blocked.append({"file": str(exc.filename), "reason": "目录不可读"})
    extensions = extensions | EXTRA
    for parent, folders, names in os.walk(root, onerror=inaccessible):
        subdirs = set(folders)
        for entry in sorted(folders + names):
            path = Path(parent) / entry
            rel = path.relative_to(root).as_posix()
            folder = entry in subdirs
            try:
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    blocked.append({"file": rel, "reason":"链接或重解析点，未跟随"})
                elif folder:
                    if entry.lower() in METADATA:
                        excluded.append({"file": rel, "reason":"元数据或缓存"})
                    elif entry.lower() in DEPENDENCIES and not include_dependencies:
                        excluded.append({"file": rel, "reason":"依赖目录，需确认边界"})
                    else:
                        continue
                elif not stat.S_ISREG(info.st_mode):
                    blocked.append({"file":rel, "reason":"非常规文件"})
                elif private_config(entry):
                    unknown.append(rel)  # 只记录位置，不打开凭据文件。
                elif (path.suffix.lower() in extensions or entry.lower() in
                      {"dockerfile","makefile","jenkinsfile","rakefile","procfile"}):
                    candidates.append(rel)
                elif path.suffix.lower() in RESOURCE_SUFFIXES:
                    resources[path.suffix.lower()] = resources.get(path.suffix.lower(), 0)+1
                else:
                    unknown.append(rel)
            except OSError:
                blocked.append({"file":rel, "reason":"路径不可读"})
            if folder:
                folders.remove(entry)
    return {"candidates":sorted(candidates),"unknown_files":sorted(unknown),"pruned":sorted(excluded,key=lambda x:x["file"]),
            "resource_counts":resources,"blocked":blocked}


def boundary_digest(discovery, unseen):
    review = {"unclassified":sorted(unseen), "directories":[item["file"] for item in discovery["pruned"]
              if item["reason"].startswith("依赖")]}
    if not any(review.values()):
        return None
    return hashlib.sha256(json.dumps(review,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


# 记录位置和类别，不打印行、值、片段或匹配内容。
_SIGNALS = {
    "credential": re.compile(r'''(?ix)(?:^|[^a-z0-9])(?:password|passwd|pwd|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|private[_-]?key|token|secret|口令|密码)["']?\s*[:=]\s*(?:["'][^"'\r\n]{3,}["']|[a-z0-9_+/.-]{6,}\s*$)'''),
    "connection": re.compile(r"(?i)\b[a-z][\w+.-]*://[^/\s:@]+:[^/\s@]+@"),
    "private_key": re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"),
    "token": re.compile(r"(?i)\b(?:bearer\s+[a-z0-9._~+/=-]{16,}|(?:ghp_|sk-|AKIA)[a-z0-9_-]{16,})"),
    "personal_data": re.compile(r'''(?i)(?:手机号|联系电话|身份证(?:号)?|id_card|phone|mobile)["']?\s*[:=]\s*["']?(?:1[3-9]\d{9}|\d{17}[\dXx])\b'''),
    "private_host": re.compile(r"(?i)://(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")
}


def sensitive(file, lines):
    for n, line in enumerate(lines, 1):
        for category, pattern in _SIGNALS.items():
            if pattern.search(line):
                yield {"file":file,"line":n,"category":category}


def python_structure(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return {"status":"parse_error"}
    definitions = []
    class Collect(ast.NodeVisitor):
        def __init__(self):
            self.current = {"calls":set(), "branches":0}
        def visit_FunctionDef(self, node):
            outer = self.current
            self.current = item = {"name":node.name,"start":node.lineno,"end":node.end_lineno,
                                   "calls":set(),"branches":0,"returns":0,"literal_returns":0}
            definitions.append(item)
            for child in node.body:
                self.visit(child)
            item["calls"] = sorted(item["calls"])
            self.current = outer
        visit_AsyncFunctionDef = visit_FunctionDef
        def visit_Call(self, node):
            f = node.func
            if isinstance(f, (ast.Name,ast.Attribute)):
                self.current["calls"].add(f.id if isinstance(f,ast.Name) else f.attr)
            self.generic_visit(node)
        def visit_Return(self, node):
            if "returns" in self.current:
                self.current["returns"] += 1
                if isinstance(node.value,ast.Constant):
                    self.current["literal_returns"] += 1
            self.generic_visit(node)
        def generic_visit(self, node):
            if isinstance(node,(ast.If,ast.IfExp,ast.Match,ast.Try,ast.While,ast.For)):
                self.current["branches"] += 1
            super().generic_visit(node)
    v = Collect()
    try:
        v.visit(tree)
    except RecursionError:
        return {"status":"parse_error"}
    return {"status":"python_ast","functions":definitions,"module_calls":sorted(v.current["calls"])}


def typescript_structure(root, paths, lib):
    parser = Path(lib).resolve(strict=True)
    if not Path(lib).is_absolute() or parser.is_relative_to(root) or parser.name != "typescript.js":
        raise ValueError("仅使用源码目录外、可信安装的typescript.js绝对路径")
    # 数据经标准输入送入编译器，不执行源码、不解析项目插件、不加载项目配置。
    script = Path(__file__).with_name("inspect_ts.cjs").resolve()
    env = {k:v for k,v in os.environ.items() if k.upper() not in {"NODE_OPTIONS","NODE_PATH"}}
    proc = subprocess.run(["node",str(script),str(parser)],input=json.dumps([str(root/p) for p in paths]),
                          text=True,encoding="utf-8",capture_output=True,cwd=script.parent,env=env,timeout=120)
    if proc.returncode:
        raise ValueError("TypeScript静态解析失败，未将错误内容写入报告")
    return json.loads(proc.stdout)


def call_candidates(records):
    defs = {}
    for item in records:
        for fn in item.get("structure",{}).get("functions",[]):
            defs.setdefault(fn["name"], []).append({"file":item["file"],"start":fn["start"]})
    for item in records:
        data = item.get("structure",{})
        names = set(data.get("module_calls",[]))
        for fn in data.get("functions",[]):
            names.update(fn["calls"])
        if data.get("functions") or names:
            data["possible_targets"] = {name:defs[name][:10] for name in sorted(names) if name in defs}
