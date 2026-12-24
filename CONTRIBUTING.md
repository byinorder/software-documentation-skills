# 参与改进

提交内容应来自你有权许可的作品。提交变更即表示同意按照本项目[非商业使用许可](LICENSE)提供该变更。修改版保留原有署名、许可和第三方声明。

先用合成数据复现问题，再补充测试。请在变更说明中写明修改日期、原因、复现方式和验证结果。不要附带客户代码、账号、原稿或申请记录。新增第三方材料须说明来源与再分发权限。

在仓库根目录的虚拟环境执行：

```text
python -m pip install -r requirements.txt
python tools/check_env.py
python skills/software-copyright-manual-z/scripts/test_manual_audits.py
python skills/software-copyright-source-material-z/scripts/test_material_pipeline.py
python -m unittest discover -s tests -v
python tools/build_release.py --check
```

两个 skill 各自独立。公共写入保护脚本在两个目录中保持一致。新增公开文件时同步检查 `release-files.txt` 和 `.gitignore`。发布脚本只按清单打包，在仓库外指定一个尚不存在的目标：

```text
python tools/build_release.py --output ../software-documentation-skills-nc-v1.0.1.zip
```

若调整字号、模板、字体或折行规则，另行用排版软件导出 PDF，逐页核对实际正文和视觉效果。
