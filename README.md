# 软件文档编写与源代码整理工具集

两项技能适用于支持 [Agent Skills](https://agentskills.io/specification) 的 AI Agent，可单独安装、分别调用，也可配合使用。不同模型在文档写作、代码分析和细节核对上的表现会有差异。

生成 Word、分析源码和核对 PDF 需要能运行 Python 的环境。

## 软件使用说明书编写

[software-copyright-manual-z](skills/software-copyright-manual-z/SKILL.md) 根据软件的实际操作过程编写、修订和检查 Word 说明书。

- 按用户任务组织章节，写清操作入口、输入条件、执行结果和出错后的处理方法。
- 图形界面配合截图说明，命令行工具提供命令和输出，接口与程序库说明参数、调用方式和返回值。
- 核对步骤与截图是否对应，检查图题、编号、标题层级、字体和段落格式。

[查看说明书样张](examples/manual.pdf)

## 源代码选取与排版

[software-copyright-source-material-z](skills/software-copyright-source-material-z/SKILL.md) 对照说明书定位源文件和原始行号，整理源代码并生成单栏 Word 文档。

- 盘点项目文件，区分自研代码、第三方依赖、自动生成内容和测试代码。
- 比较不同文件排列顺序，列出各方案收录的核心处理逻辑和遗漏的功能环节。
- 核对原文、折行和前后页的连续性，再用导出的 PDF 检查实际页数和每页正文。

[查看源代码样张](examples/source.pdf)

## 说明书与源码联合核对

以[跨日工时核算工具](examples/README.md)为例，说明书写明加上 `--total` 后只显示合计。联合核对会分别定位接收参数、跳过每日明细和输出合计的代码。如果选出的页面只包含参数声明，报告会指出还缺哪段实现。

---

[安装说明](docs/install.md) · [使用示例](docs/usage.md) · [合作留言 · 公开可见](https://github.com/byinorder/software-documentation-skills/issues/new) · [非商业使用许可](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)
