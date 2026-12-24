"""按完整源文件分词。只用于排版与证据初筛，不评价业务含义。"""
from collections import defaultdict
from pathlib import Path
from functools import lru_cache

ALIASES = {
    "py pyw pyi": "python", "js jsx cjs mjs": "javascript", "ts mts cts": "typescript",
    "tsx": "tsx", "vue": "vue", "java": "java", "kt kts": "kotlin",
    "c h": "c", "cpp hpp cxx cc hh": "cpp", "cs": "csharp", "go": "go", "rs": "rust",
    "html htm": "html", "xml xaml": "xml", "css": "css", "scss": "scss", "less": "less",
    "php": "php", "rb": "ruby", "swift": "swift", "dart": "dart", "lua": "lua",
    "sql": "sql", "r": "r", "sh bash": "bash", "ps1 psm1": "powershell", "bat cmd": "bat",
    "scala": "scala", "pl": "perl", "fs": "fsharp", "proto": "protobuf", "ex exs": "elixir",
    "erl": "erlang", "hs": "haskell", "jl": "julia", "vb": "vb.net", "pas": "pascal",
    "clj": "clojure", "groovy gradle": "groovy", "matlab": "matlab", "json": "json",
    "yaml yml": "yaml", "toml": "toml", "ini cfg": "ini", "zig": "zig", "sol": "solidity",
}
LANG = {ext: alias for extensions, alias in ALIASES.items() for ext in extensions.split()}


@lru_cache(maxsize=80)
def builtin(alias):
    from pygments.lexers import get_all_lexers, get_lexer_by_name
    if alias and any(alias in names for _, names, _, _ in get_all_lexers(plugins=False)):
        return get_lexer_by_name(alias, stripnl=False, ensurenl=False)


def classify(file, lines):
    kinds = ["unknown" if x.strip() else "blank" for x in lines]
    if not lines:
        return kinds
    try:
        lexer = builtin(LANG.get(Path(file).suffix.lower().lstrip(".")))
    except ImportError:
        return kinds
    if lexer is None:
        return kinds
    from pygments.token import Comment, String, Error
    flags = [set() for _ in lines]
    source = "\n".join(lines)
    cursor = row = 0
    for pos, token, value in lexer.get_tokens_unprocessed(source):
        if pos != cursor or source[pos:pos+len(value)] != value:
            return kinds
        cursor += len(value)
        comment = (token in Comment and token not in Comment.Preproc and token not in Comment.PreprocFile) or token in String.Doc
        for j, piece in enumerate(value.split("\n")):
            row += int(j > 0)
            if piece.strip():
                flags[row].add("comment" if comment else "unknown" if token in Error else "code")
    if cursor != len(source):
        return kinds
    for i, found in enumerate(flags):
        if "code" in found:
            kinds[i] = "code"
        elif found == {"comment"}:
            kinds[i] = "comment"
    return kinds


def program_indices(records):
    grouped = defaultdict(list)
    for record in records:
        grouped[record.get("file", "test.py")].append(record)
    indices = set()
    for name, group in grouped.items():
        if all("line_kind" in x for x in group):
            kinds = [x["line_kind"] for x in group]
        else:
            kinds = classify(name, [x["text"] for x in group])
        indices.update(x["index"] for x, kind in zip(group, kinds) if kind == "code")
    return indices
