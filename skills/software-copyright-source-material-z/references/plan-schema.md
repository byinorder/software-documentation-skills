# 选取计划与核对数据

## 计划版本二

```json
{
  "schema_version": 2,
  "software_name": "示例软件",
  "version": "V1.0",
  "project_root": "填写冻结源码目录的绝对路径",
  "snapshot_id": "commit-or-frozen-date",
  "deposit_mode": "ordinary",
  "blank_line_policy": "omit",
  "blank_line_reason": "省略纯空行，保留全部非空原行和原始行号",
  "source_inventory": [
    {"file": "src/main.py", "classification": "first_party_production", "encoding": "utf-8", "sha256": "真实64位文件哈希", "reason": "申请版本生产入口"},
    {"file": "vendor/library.py", "classification": "third_party", "encoding": "utf-8", "sha256": "真实64位文件哈希", "reason": "第三方许可证与来源已核对"}
  ],
  "inventory_review": {"complete": true, "basis": "核对完整目录、构建入口、调用依赖及非程序资源边界", "reviewed_at": "填写实际核对日期 YYYY-MM-DD"},
  "source_sequence": [{"file": "src/main.py", "selection_reason": "完整打印真实入口"}],
  "layout": {"columns": 1, "font_name": "Consolas", "cjk_font_name": "SimSun", "font_size_pt": 9, "line_spacing_pt": 10.5, "margin_mm": 18},
  "coverage_policy": {"all_major_required": true, "minor_details_may_be_omitted": true, "core_min_share": null, "basis": "主要功能涉及、普通少选、特色优先"},
  "rules_review": {"date": "填写实际核对日期 YYYY-MM-DD", "url": "https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html", "basis": "第十、十七条，一般交存"}
}
```

source_inventory列出人工复核的全部程序候选，图片和纯数据不强制当作程序。classification限first_party_production、third_party、generated、test、tool、resource。每项需要哈希、编码和分类依据。inventory_review说明完整程序边界的人工复核，脚本不能证明人工清单没有遗漏。

全部first_party_production文件必须在source_sequence各出现一次；其他分类不得混入自研生产序列。入口或脚本按真实用途分类，不按文件名直接排除。非UTF-8明确编码，禁止静默替换乱码。

序列项只代表完整文件；显式行号必须一至文件末行。禁止同文件重复、反向、跳过中间段或跨文件碎片重复。候选函数范围放对应表，不能用解释文字豁免连续性。

旧计划标记legacy_plan_requires_migration。旧范围跳跃仍报错误；旧“预计页数”和“通过”不能继承为新材料已验证。

## material-evidence.json

版本三记录计划、快照、冻结文件、字体和 Word 的校验值。full_records 保存文件名、原始行号、索引、折行片段长度 part_lengths、完整序列页号；selected_records 增加提交页号。full_pages 保留分页索引、视觉行数、非空行数和识别出的程序行数；submission_sequence_pages 记录交存窗口。

复核时重新读取冻结源码，逐行重建折行片段，并与 Word 比较。新证据不保存 text 或 parts。旧版明文证据可读，仍按敏感文件管理。generation_only 代表尚未核对实际渲染。证据中的文件名、位置和哈希仍属内部资料。

## coverage.json

```json
{
  "features": [
    {"id": "F001", "manual_section": "4.1", "name": "业务校核", "tier": "core", "required": true, "minimum_evidence": "implementation", "evidence": [{"file": "src/main.py", "start_line": 10, "end_line": 80, "level": "implementation", "kind": "rule", "semantic_review": "输入校验、规则分支和结果输出，与章节同一业务对象"}]}
  ],
  "review": {"manual_complete": true, "basis": "逐节核对最终说明书，翻页不单列为业务", "weight_basis": "比较最终核心原行并集与普通支持占比，说明本次连续窗口取舍", "reviewed_at": "填写实际核对日期 YYYY-MM-DD", "manual_sha256": "真实说明书SHA-256"}
}
```

tier限core、major、ordinary、detail，证据level限implementation、integration、data、declaration。共享实现归implementation，须解释具体作用。semantic_review说明原行实际动作，不能仅填有对应。

特色默认最低implementation；普通依任务可用集成或数据处理。仅在完整序列存在但窗口没有的记录not_in_submission。范围只部分入选记录partial，不能称完整算法。

## 功能环节与联办

每个必需环节至少一条证据完整入选且达到该功能的最低证据层级。不同环节缺一不可，同一 step 下只能放可独立完成该环节的替代实现。分散的必要代码各用一个环节名。辅助记录填 auxiliary 为 true，不占用必需环节。旧表未声明 required_steps 时，每段单独视为必需，单段沿用原行为。仅有输入校验时不得把整个计算过程登记为已核实。

下例为 features 中的单项。原行、环节与用途按实际项目填写。

```json
{
  "id":"F01", "task_ids":["settle"], "manual_section":"4.2 班次核算",
  "name":"跨班次工时核算", "tier":"core", "required_steps":["split","sum"],
  "evidence":[
    {"step":"split","file":"hours.py","start_line":8,"end_line":17,"level":"implementation","kind":"rule","semantic_review":"在换班时刻划分计时区间"},
    {"step":"sum","file":"hours.py","start_line":22,"end_line":31,"level":"implementation","kind":"calculation","semantic_review":"按班次汇总有效时长"},
    {"auxiliary":true,"file":"hours.py","start_line":37,"end_line":40,"level":"integration","kind":"integration","semantic_review":"传递核算结果"}
  ]
}
```

联办时在计划 coverage_policy 中设置 "joint_review":true。使用 software-copyright-manual-z 的 audit_task_coverage.py 核对最终文稿和全文证据图，图中 scope 为 full。将任务审查报告本身的 SHA-256 写入 coverage.json 的 review.manual_audit_sha256，最终验证和方案比较均增加 --manual-audit 任务覆盖审查.json。review.manual_sha256 对应同一份 Word。两侧同名、同版、同快照，manual_section 使用报告中的完整标题。每个任务须在代码表登记，允许明确记录未入选的细节。task_ids 省略时以功能 id 关联，必需环节不能缩减。没有联办需求时独立运行，报告 task_alignment 为 not_requested。

## 静态核对

```text
python <技能目录>/scripts/coverage_review.py plan.json --coverage coverage.json --manual manual.docx --manual-audit 任务覆盖审查.json --report repository-check.json
```

只查源码范围和任务关联。独立核对不关联任务报告时省略 --manual-audit。repository_only 不评价选取比例，不要求本次登记规则记录或分页。plan_status 单列原计划状态。生成材料仍须完成正式校验。

## render-review.json

绑定document_sha256、pdf_sha256，记录reviewed_at、all_pages_reviewed、readable、no_clipping、headers_and_page_numbers_correct、basis和实际发现。保留全部页预览或检查记录。脚本核对声明与绑定，不代替视觉判断。

最终报告分别输出来源、格式、覆盖、权重、渲染状态。fail或unverified保留在交付说明，不输出登记获批预测。
