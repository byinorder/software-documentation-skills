# 运行环境与跨宿主使用

本skill依靠文件读取、Python执行和实际页面或文档检查，不调用特定模型API。Codex、Antigravity及其他支持SKILL.md的宿主沿用同一业务规则，执行时使用各自已有工具。agents/openai.yaml仅提供Codex界面元数据，不能代替其他宿主的发现或触发配置。

## 路径与产物

先以当前已加载SKILL.md的父目录确定技能根目录，脚本和参考资料从该目录定位。项目源码、文稿、证据图与输出从当前项目或用户指定路径定位。不能假设终端当前目录就是技能目录，也不把产物写进安装目录或assets。

脚本路径使用已解析的绝对路径并加引号；输入输出路径同样明确。截图清单中的相对file由证据图所在目录解析，默认只读取该目录内的截图。其他位置须用 --screenshot-root 明确指定可信目录，移动证据图时共同核对这些路径。中文路径使用UTF-8运行模式，JSON读写保持UTF-8。宿主已提供可用Python时优先复用。

命令示例中的<skill-root>和<工作目录>须替换为当前真实绝对路径：

```text
python -X utf8 "<skill-root>/scripts/create_manual_template.py" "<工作目录>/说明书起稿.docx" --software-name "已核对软件全称" --version "已核对版本" --program-form gui
python -X utf8 "<skill-root>/scripts/audit_manual_docx.py" "<工作目录>/说明书.docx" --fail-on-issues --json-out "<工作目录>/内部核对/格式审查.json" --md-out "<工作目录>/内部核对/格式审查.md"
python -X utf8 "<skill-root>/scripts/audit_task_coverage.py" "<工作目录>/说明书.docx" "<工作目录>/功能证据图.json" --out "<工作目录>/内部核对/任务覆盖审查.json"
```

## 依赖与能力检查

本地验证使用Python3.11、python-docx1.2.0和Pillow13.0.0，依赖版本见根目录requirements.txt。Word生成需要python-docx；图片原始尺寸、比例检查与脚本回归需要Pillow。优先检查现有环境，确有缺失时按宿主权限和用户授权补齐，不更改其他宿主的全局环境。

```text
python -X utf8 -c "import sys, docx, PIL; print(sys.version); print(docx.__version__, PIL.__version__)"
python -X utf8 -m pip install -r "<skill-root>/requirements.txt"
```

第一次运行相关脚本先看--help，按实际软件形态和用户模板选择参数。--program-form支持gui、cli、api、library、background、mixed与other；它只调整起稿提示，不调查实现、不生成可信截图、不将占位内容变成事实。非gui模板使用不同任务标签，格式审查采用--module-layout integrated；自定义版式和无编号说明另传对应参数。

未装Pillow或图片无法解码时，格式报告通过skipped_checks记录未执行项，不得声称全部图片比例已经检查。退出码只表示已执行的结构检查结果；仍需读issues、review_notes、skipped_checks与manual_checks_required。

Word分页和PDF导出使用实际可用的Word、LibreOffice或宿主转换器，PDF页面由实际可用渲染工具检查。Python依赖不提供这些能力。缺少转换器或渲染工具时准确记录未完成范围，不能把保存DOCX当作视觉验收。

## 分发边界

迁移保留SKILL.md、references、scripts、assets和requirements.txt，名称保持software-copyright-manual-z。__pycache__和.pyc不进入分发包。Codex元数据可保留供Codex使用，不要求其他宿主读取。安装位置依目标宿主当前发现规则确定，不在可移植说明中固定用户目录。
