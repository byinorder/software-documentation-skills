# Word生成与最终核对

## 工具流程

先通过版本二计划校验。生成器使用 python-docx、Pillow 和 Pygments，PDF 核对使用 pypdf。依赖见本 skill 的 requirements.txt。自动识别常见字体，手动指定时同时核对 Word 中的字体名称。

```text
python <技能目录>/scripts/build_source_material.py plan.json --output <独立目录> --font-path <等宽字体文件> --cjk-font-path <中文字体文件>
```

生成器测量字体宽度并无损折行，按可容纳视觉行数及每页原行数平衡完整分页，输出提交Word和material-evidence.json。需要内部完整Word时加--full-document。生成成功仅表示设计分页，仍须实际打开和渲染。

实际导出提交PDF后运行：

```text
python <技能目录>/scripts/verify_source_material.py plan.json material-evidence.json submission.docx --pdf submission.pdf --coverage coverage.json --manual manual.docx --render-review render-review.json --report final-check.json
```

缺少渲染、覆盖或人工核对保留unverified并退出二，确定性错误退出一，各要求均通过才退出零。计划零退出与最终零退出含义不同，都不代表登记获批。

其他生成器须保留相同来源数据。旧材料可迁移，但必须以实际冻结文件和原始记录转换，不凭页数编造证据。

完整程序超过六十页时，生成时加--full-document，并导出其完整PDF。最终校验增加--full-document full.docx --full-pdf full.pdf，比较全部完整页的实际正文及前后窗口；否则来源连续性保留未验证。完整Word和PDF归内部核对，不作为并列提交文件。

## 不变量

- 正文、注释、空格不改写。复核时按 part_lengths 从冻结原行恢复各片段，拼接后须与原行相同。
- 空白、表头、页眉、行号、标题和折行不增加程序行数。
- 全部生产文件逐行组成完整序列，全部序列逐页形成交存窗口；两步分别核对。
- 显式分页符不保证Word实际分页，字体替换、段落间距和尾部空段落可能产生额外页。
- 调整字号、折行或顺序后重算完整源程序分页与对应，不能只改提交页。
- 末页不够最低行数时平衡完整序列。程序过短时查证特殊情形，不补写或重复代码。

## 最终检查

自动检查冻结哈希、严格解码、完整原行、无重复跳跃、窗口一致、Word正文、A4、单栏、原行数及PDF实际页数和逐页正文。

PDF提取应去除页眉页脚、保留代码顺序。提取乱码须视觉复核并说明未知状态。必要时渲染完整Word，比较其实际前后页与提交PDF，区分设计分页和真实全程序分页。

视觉检查覆盖全部提交页，关注长行、中文、文件切换、交存窗口交界和末页，检查截断、重叠、乱码、字号、额外空白及页码。记录日期、实际发现、全部页检查状态，绑定Word和PDF哈希，禁止预填全true。

每次说明自动实检、人工语义及视觉核实、未验证项。旧测试证据注明日期和快照，不把文档改版说成软件重测。

## 交付

当前提交Word唯一。完整打印文件、PDF预览、大量截图和旧版归内部核对，用户指定另一个目录时复制后比对哈希。压缩包检查清单，避免并列多个可提交版本。

## 方案试排

有取舍时，按真实模块职责提出一至四个不同于原计划的顺序。orders.json 示例：

```json
[{"name":"核算模块在前","basis":"依次安排核算、查询与导出模块","files":["hours.py","query.py","export.py"]}]
```

```text
python <技能目录>/scripts/compare_plans.py plan.json --orders orders.json --manual manual.docx --coverage coverage.json --font-path <等宽字体文件> --cjk-font-path <中文字体文件> --report comparison.json
```

联办增加 --manual-audit 任务覆盖审查.json。基线自动加入，同一版本、字体和版式，全部自研文件恰好一次。按整套设计分页比较环节、页码和权重，只从满足要求的候选中推荐。无合格方案时保留各项缺口，返回2。核对模块顺序合理性后更新计划，重做计划核验、生成和实际分页检查。不得以试排结果代替交付验收。

## 统计口径

脚本按文件语言识别程序行。纯注释、可识别的文档字符串、空行和未识别行不计入 50 条，但按原文保留，纯空行按计划处理。相同行号的折行只算一次。混合语言、预处理器、特殊语法可能识别不全，需复核。程序过短或字宽冲突时保留核对结果，不拼凑行数。代码行筛选为本项目的保守口径，不是额外的法定条件。
