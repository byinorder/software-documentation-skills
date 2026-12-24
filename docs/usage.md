# 用一份合成项目练习

[hours.py](../examples/demo-project/hours.py) 是命令行程序，不需要浏览器、账号或数据库。下列命令在仓库根目录运行，python 指已安装依赖的解释器。首次练习先按[安装说明](install.md)创建外部目录。

```text
python examples/demo-project/hours.py "2026-04-01 22:30" "2026-04-02 01:15"
```

终端依次显示 90 分钟、75 分钟和合计 165 分钟。末尾添加 `--total` 后只显示合计。换成 23:59 到次日 00:01 时，两段各显示 0.02 小时，合计是 0.03 小时。程序按总分钟数换算合计，避免逐段舍入累积误差。

## 调用示例

以下用 `$技能名` 指定技能。若所用工具采用其他调用方式，在技能列表中选择相应名称即可。

> 使用 $software-copyright-manual-z，根据 examples/demo-project/hours.py 写一页使用说明。保留可复制的命令、计算结果、只看合计和时间输入错误的处理办法。示例不用截图。将起稿放在仓库外的“软著练习-01/02-内部核对”。

> 使用 $software-copyright-source-material-z，对照前面的说明检查跨日分段、汇总和仅显示合计。给出文件名、原行和验证结果，区分参数声明与真正处理结果的代码。只审查源码，不做交存排版。

核对原行可参考[示例说明](../examples/README.md)。试写正式项目时换成自己的冻结版本、实际入口、版本号和输出目录，不沿用示例数据。

## 手动运行脚本

```text
python skills/software-copyright-manual-z/scripts/create_manual_template.py "../软著练习-01/02-内部核对/起稿.docx" --software-name "跨日工时核算工具" --version V1.0 --program-form cli
python skills/software-copyright-source-material-z/scripts/inventory_source.py examples/demo-project --json-out "../软著练习-01/02-内部核对/inventory.json"
```

起稿含占位内容，需要填入经核实的使用过程。盘点结果列出候选文件、函数和风险位置。审查原稿前保留未修改副本。

| 工作目录 | 存放内容 |
| --- | --- |
| 01-原始材料 | 用户确认可处理的原件副本，冻结源码可单独存放 |
| 02-内部核对 | 起稿、计划、证据表、报告、完整打印序列 |
| 03-截图 | 脱敏截图，独立目录用 `--screenshot-root` 指定 |
| 04-正式交付 | 只放已核对的最终文件 |
| 05-历史版本 | 人工留存的旧稿。程序不会自动搬移文件 |

## 正式核对

1. [说明书任务表](../skills/software-copyright-manual-z/references/evidence-map-schema.md)记录软件名、版本、快照、任务和截图依据。文稿有改动时重新计算哈希并复核。
2. [源码计划](../skills/software-copyright-source-material-z/references/plan-schema.md)使用版本二。只看实现时运行 `coverage_review.py`，可省略交存方式、规则记录和版式。核对多项任务时用相同任务编号连接报告。
3. 生成前按[登记办法](https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html)和受理提示核对实际条件，记录日期、官方详情页和适用依据。普通方案按[生成流程](../skills/software-copyright-source-material-z/references/document-workflow.md)操作。超过 60 页时加 `--full-document`，另行导出完整 PDF 核对前后窗口。
4. Word 导出 PDF 后运行最终复核。结构、来源、功能证据、真实分页和视觉可读性分开判断。`unverified` 表示仍缺证据。程序不会替使用者填写人工确认或代为申请。
