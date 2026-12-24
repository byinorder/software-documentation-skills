# 用户任务与功能证据图

## 用途

证据图同时保存真实功能依据和正文任务覆盖。它用于确认软件有哪些已实现任务、工作人员怎样办理、内容写在哪里、截图解释什么。不能只记录文件名和算法名称。

先从实际使用方式、入口、调用及处理关系建立任务清单，再为每项填写证据。菜单、按钮及角色仅在适用时调查。任务清单独立于已写正文，否则遗漏任务可能从一开始就没有进入清单。局部修改记录scope及该范围的调查依据，不能据此宣称全文覆盖。

为当前申请版本建立图，不混用旧说明书和历史截图。修订时保留已有有效证据并补充任务层信息，不为满足新格式删除原有代码依据。

## 推荐JSON

以下是结构示例，示例中的软件、路径和功能不构成待写软件事实。按实际对象替换。

```json
{
  "scope": "full",
  "software_name": "设备运行记录系统",
  "version": "V1.0",
  "snapshot_id": "申请版本日期或提交标识",
  "program_form": "Windows桌面程序",
  "operation_chapter": "四、软件操作说明",
  "section_responsibilities": [
    {"section": "三、软件总体功能", "purpose": "解释模块分工及结果交接"},
    {"section": "四、软件操作说明", "purpose": "解释用户任务、入口与反馈"}
  ],
  "task_inventory": [
    {"id": "operation-create", "disposition": "documented", "reason": "实际存在的主要任务"}
  ],
  "features": [
    {
      "id": "operation",
      "manual_section": "4.2 运行管理",
      "page_name": "运行管理",
      "priority_reason": "运行记录与费用核算共享已复核用量",
      "frontend_files": ["src/pages/operation.js"],
      "api_routes": ["POST /api/operations"],
      "backend_files": ["server/operation.js"],
      "data_sources": ["设备资料", "运行记录"],
      "originality_evidence": ["设备与记录关联", "角色复核后带入核算"],
      "tasks": [
        {
          "id": "operation-create",
          "title": "登记运行记录",
          "interaction_kind": "gui",
          "user_role": "运行管理人员",
          "trigger": "设备完成一次运行后",
          "preconditions": ["设备资料已经登记"],
          "entry_path": ["底部运行管理", "选择设备", "新增运行记录"],
          "window_behavior": "打开新增记录窗口",
          "inputs": ["运行开始和结束时间", "用量", "记录编号"],
          "process": ["检查时段完整性", "保存所属设备的记录"],
          "feedback": "保存后窗口关闭，历史列表加入新记录",
          "result_state": "待复核",
          "next_step": "质量人员从记录的复核入口继续核对",
          "exceptions": ["缺少结束时间时提示补充"],
          "manual_anchor": "1.登记运行记录。",
          "evidence_refs": ["src/pages/operation.js:120", "运行验证记录-01"],
          "verification": {
            "status": "verified",
            "method": "代码与真实运行操作核对",
            "reference": "运行验证记录-01"
          },
          "screenshots": ["图4-2"]
        }
      ],
      "gaps": []
    }
  ],
  "screenshots": [
    {
      "figure": "图4-2",
      "file": "screenshots/operation-create.png",
      "module": "4.2 运行管理",
      "task_ids": ["operation-create"],
      "purpose": "解释新增记录的输入和提交入口",
      "business_object": "当前代表性设备",
      "state": "新增记录窗口打开",
      "window_frame": "原生Windows标题栏",
      "visual_review": "verified"
    }
  ]
}
```

## 字段填写标准

task_inventory来自实际软件调查。documented表示主要任务需要写入正文；excluded表示与本次说明书范围无关或用户明确排除，填写具体原因。不得把难写的主要功能随意标为excluded。没有实际实现的按钮不作为已实现任务。

tasks以独立业务或调用任务为单位。interaction_kind可为gui、cli、api、library、background、mixed或other；未填写时兼容旧图形界面记录。other另外填写interaction_description，按真实触发、输入和反馈解释，不因不属于已有分类而拒绝处理。

entry_path记录实际入口：图形界面可以是菜单及按钮，命令行可以是命令与参数，接口可以是调用入口，程序库可以是初始化与方法，后台任务可以是配置及触发方式。gui与mixed需填写真实window_behavior，其他类型无需窗口字段。user_role、result_state、next_step及exceptions按实际适用性填写，不强制生成岗位、持久状态或后续模块。

inputs和preconditions只填写实际需要的信息。纯查看任务可以没有输入和状态变化，但要说明查看入口、显示内容和结束位置。next_step可以说明任务完成，不为它虚构后续模块。

process填写具体校验、计算、保存、关联、复核或状态处理，不仅填“算法计算”。feedback写实际界面反馈；result_state写实际状态或“查看不改变记录”；exceptions只列已实现且影响操作的情况。

verification的status仅在声明范围已完成核对时标verified；未完成标pending，method与reference说明实际方式及依据。可增加checks，逐项记录aspect、status、method及reference。not_applicable仅用于确实不适用的方面，并记录reason；代码已核对与运行尚未核对分别记录，不能混为运行通过。全部不适用不能作为已验证依据。

manual_section使用实际章节标题，不要求固定章号；manual_anchor使用能够定位该任务的正文片段，可以是编号动作名、调用标题或其他明确片段，应当在声明章节范围内出现。脚本兼容直接声明的章节名称与默认二级标题，复杂嵌套和未识别结构仍需实际核对。一个任务可以由连续多段解释；多个相关小操作可以归入一项，但每项独立信息需要保留。

修订时，容易写错的条件可以在任务上加 critical_text，例如 "critical_text":["仅导出所选仓库","温差超过 5 ℃ 时报警"]。只登记必须逐字保留、且与 manual_anchor 同段的原文，按实际任务选用。续段、语义近似、否定关系和分支顺序由人工复核。该项不用于强制固定文风。

新稿操作编号默认与动作名连写。覆盖脚本兼容旧稿与Word自动列表在编号后的间隔，只规范化匹配键，不改写正文，也不忽略动作名称内部的空格差异。

screenshots允许为空，表示该任务通过文字、调用示例或共享图定位，不要求每项配图。图形界面的关键窗口和具有解释价值的结果按需安排图，缺少必要图示时在gaps记录。内部screenshots记录可以增加kind区分真实界面、终端或输出、解释图；图题与正文准确说明其用途，不将解释图当成运行证据。

originality_evidence记录业务条件和程序表达，不能直接记录Electron、React或数据库名称作为业务特色。priority_reason用来决定详略，不作为夸大结论。

需要独立特点小节时，可在内部记录design_points，将每项拟写特点对应到具体机制、解决的任务、结果用途、实现与使用依据、正文位置，并说明与其他特点的信息边界。记录可采用现有证据图字段或简明核对表，不要求为每份说明书新建专门文件。未采用的候选仅在取舍需要复核时记录原因，数量随实际机制变化。特点记录不替代完整任务清单，不将来源函数或自评分直接写入申请正文。

## 使用与更新

无界面任务可以只保留title、interaction_kind、trigger、entry_path、process、feedback、manual_anchor、evidence_refs、verification及按需inputs等字段。真实返回值是结果，调用程序可以是使用者，任务可以直接完成；无需使用“无窗口弹出”等无意义填充来通过审查。

证据字段采用同一判断结构，具体依据随软件变化。不能将代码文件数量、接口数量或某个引用存在当作功能完整性的证明。

先建立inventory，再填任务证据和章节分工，完成正文后回写anchor与图号。避免为了让检查通过而按已写正文倒推清单。

正文版本变化时核对anchor；截图重截时核对file、state、business_object和图题；程序变更时核对snapshot、入口、计算和状态。

旧证据图只有features与输入输出时，可以继续用于代码追溯，但任务覆盖未建立，不能声称操作完整。逐模块补齐任务后再进行完整验收。

## 自动检查的范围

scripts/audit_task_coverage.py检查任务清单与已写任务的对应、必要记录是否填写、锚点是否位于正确模块、图号和截图路径是否存在、验证状态是否仍待处理。

这些都是内部材料与正文的结构核对。填写verified、填写接口、找到一个锚点，都不证明功能真实实现；代码、真实操作和截图内容仍由执行者核对并记录依据。

## 联办核对

全文复核时证据图顶层显式填写 "scope":"full"。同一申请版本沿用 software_name、version、snapshot_id 和稳定的任务 id。改标题时保持 id。任务引用的图号和截图的 task_ids 双向登记。确有多个必需环节时，在任务内增加 "required_steps":["match","calculate","explain"]，名称按实际机制确定。环节名仅用于内部核对。单项说明书无需额外生成代码材料。

联办时使用最终 Word 重新运行 audit_task_coverage.py。其输出 manual-task-review/1 含身份、文档和证据图摘要、任务、章节、必需环节、图像对应及核对状态。交给 software-copyright-source-material-z 的 --manual-audit；代码表按 task_ids 关联同一章节的任务，每个任务的必需环节须在对应功能中完整列出。跨章证据按任务分别登记，共享原行只计一次。文稿、证据图或截图变化后更新报告及关联，局部审查不得作为全文报告。

截图路径以证据表目录为基准。截图单独存放时，用 --screenshot-root 指定允许读取的目录，file 填写从证据表出发的相对路径。报告保留标题、问题位置等线索，不对外发布。
