# 源码复核

盘点、计划和报告均放在冻结源码目录外。先看 inventory_source.py 的 discovery，再与生产入口、构建清单、路由和依赖核对。默认检查 runtime、reports、vendor、build、tests 等目录，目录名不决定来源。大文件和解码失败项进入 skipped，仍须分类并按实际编码核查。

- candidates：每个候选都应在 source_inventory 出现。计划验证会独立核对目录，缺项列在 missing_candidates。--extensions 为追加后缀，计划中用 extra_extensions 数组保持一致。
- pruned：列出跳过的缓存、版本管理目录、依赖目录。确有生产实现落在依赖目录时，用 --include-dependencies 重新盘点，计划中设 include_dependencies 为 true。
- unknown_files、resource_counts：排查专用脚本及混合资源。明确属于程序的文件须补入清单。复核其余未知文件和依赖目录后，把计划校验报告中非空的 boundary_sha256 和具体依据 boundary_basis 写入 inventory_review。摘要只绑定未分类路径和依赖目录名称，不证明其内容。
- blocked：不跟随软链接和重解析点。缺少可读源码时保留未验证状态，使用经确认的独立冻结副本重试。

## 从入口定位实现

Python 默认使用 AST。已有可信 Node 和 TypeScript 时，以 --typescript-lib 指定项目外受信安装的 typescript.js 绝对路径，分析 JS、TS、JSX 和 TSX。不要使用待审项目提供的解析器。其他语言、解析失败和未启用解析的文件须另查。无需运行项目。

structure 记录函数范围、调用名、分支、返回和字面量返回次数。possible_targets 仅按同名列出至多十个候选。沿真实入口检查导入与别名、前端请求和后端路由、实参、约束、处理、结果去向。无调用命中不能断言代码闲置；固定字面量可能是错误分支。静态线索不等同于运行记录。

## 敏感内容

常见凭据文件、.env 及其分环境变体默认只记相对路径，不读取正文。核对 unknown_files 后记录排除依据。扫描未命中仍需检查自定义密钥位置和测试数据。内部报告中的路径、函数名与哈希不用于公开反馈。

sensitive_locations 只记文件、行号和类别。真实凭据、个人资料和内部地址不写入报告。--risk-term 只用于非敏感旧名称等提示，报告以编号引用。检查上下文、拼接表达式和未解码项，不能凭零命中宣称无敏感内容。

计划验证再次检查全部生产原行。发现候选时先暂停生成，确认误报后在计划 sensitive_review 数组逐项登记 file、line、category、sha256、result、basis、reviewed_at，result 限 false_positive，sha256 为本次文件摘要。真实敏感内容按材料规则处理，禁止改写原行或标记为误报。完整打印记录含源码原文，只留在内部目录。
