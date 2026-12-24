# 安装和首次使用

## 在 AI Agent 中安装

下载并解压仓库。从 `skills` 中选取所需目录，按所用工具的说明导入，保留目录名和内部结构。两个目录都含有独立的 `SKILL.md`、参考资料、脚本和依赖清单，无需同时安装。

- `software-copyright-manual-z`：编写与检查软件使用说明书。
- `software-copyright-source-material-z`：定位和选取源代码，核对排版与功能覆盖。

支持按名称选择技能的工具，可从技能列表分别调用。需要联合核对时，在同一任务中指定两项技能，提供同一软件版本的源码和说明书。不同工具的安装目录、调用语法和执行权限有所不同。

## 安装示例：Codex

1. 在解压后的 `skills` 中复制所需的完整文件夹。
2. Windows 按 Win + R，输入 `%USERPROFILE%\.agents\skills`。没有这个目录时在个人目录下依次新建 `.agents` 和 `skills`。macOS 或 Linux 对应 `~/.agents/skills/`。限当前项目使用时放在项目根目录的 `.agents/skills/`，申请源码另存一份干净副本。
3. 目录结构应为 `.agents/skills/software-copyright-manual-z/SKILL.md`。已有同名安装时，先把旧版备份到所有技能目录之外。避免在 `.codex/skills` 和 `.agents/skills` 重复安装。
4. 在 Codex 对话框输入 `$` 搜索原名，未显示时重新启动。其他支持 SKILL.md 的工具采用各自的安装路径。

文字修订只需能读取材料。检查图片、生成 Word、按行复核源码和读取 PDF 时，需要可执行 Python 的环境。安装依赖后，使用该环境中的 Python 运行脚本。

## Windows 环境

开发和测试使用 Python 3.11。解压后，在能看到 README.md 的目录打开 PowerShell，依次运行：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tools\check_env.py
.\.venv\Scripts\python.exe tools\new_workspace.py ..\软著练习-01 --source examples\demo-project
```

脚本只新建空目录，不复制文件。已有同名目录时，可换用“软著练习-02”。将虚拟环境解释器的绝对路径和工作目录告诉 Codex，避免它改用未安装依赖的 Python。

## macOS 和 Linux 环境

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/check_env.py
.venv/bin/python tools/new_workspace.py ../软著练习-01 --source examples/demo-project
```

Linux 需要等宽西文字体和中文字体。Ubuntu 可使用 fonts-dejavu-core 和 fonts-noto-cjk。找不到字体时，`check_env.py`、生成器、方案比较和源程序回归均支持 `--font-path` 和 `--cjk-font-path`。模板默认字体见[排版说明](../skills/software-copyright-manual-z/references/word-format-profile.md)。实际导出端须有对应字体，缺字或替换字体后须重新核对分页。

## 其他依赖

- 只安装其中一个 skill 时，使用该目录自己的 `requirements.txt`。
- PDF 由 Word 或其他排版软件实际导出。核对脚本读取已有 PDF，不要求使用特定云服务。
- Python 的结构提取使用标准库。JS 和 TS 的深入语法分析另需 Node.js 与可信安装的 TypeScript，使用 `--typescript-lib` 指定源码目录外的 `typescript.js` 绝对路径。不要加载待审项目里的解析器。
- [操作练习](usage.md) · [常见问题](faq.md) · [Codex 官方技能文档](https://developers.openai.com/codex/skills/)
