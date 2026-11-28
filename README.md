<!-- auto-mas:i18n
{
  "display_name_i18n": {"zh_CN":"BAAH 专项","en":"BAAH adapter","ja":"BAAH アダプター"},
  "description_i18n": {"zh_CN":"在 AUTO-MAS 中管理 BAAH 托管与账号。","en":"Manage BAAH instances and accounts in AUTO-MAS.","ja":"AUTO-MAS で BAAH の実行設定とアカウントを管理します。"},
  "tags_i18n": {"zh_CN":["蔚蓝档案","脚本适配"],"en":["Blue Archive","Script adapter"],"ja":["ブルーアーカイブ","スクリプト"]}
}
-->

# AUTO-MAS BAAH Adapter

AUTO-MAS 的 BAAH 专项插件。当前仓库已配置打包与发布，托管执行和编辑页正在从主程序迁移。

## 发布

分支推送和拉取请求都会构建 wheel 和源码包。维护者准备发版时，更新 `pyproject.toml` 的版本和 `CHANGELOG.md`，再推送与版本一致的 `v<版本>` 标签。`publish.yml` 会校验包元数据，并通过 GitHub 的 `pypi` 环境将同一批构建产物上传至 PyPI。
