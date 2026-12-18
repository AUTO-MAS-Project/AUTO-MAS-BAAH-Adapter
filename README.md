<!-- auto-mas:i18n
{
  "display_name_i18n": {"de_DE":"BAAH-Adapter","sv_SE":"BAAH-adapter","zh_TW":"BAAH 專項","zh_CN":"BAAH 专项","en":"BAAH adapter","ja":"BAAH アダプター"},
  "description_i18n": {"de_DE":"BAAH-Instanzen und -Konten in AUTO-MAS verwalten.","sv_SE":"Hantera BAAH-instanser och konton i AUTO-MAS.","zh_TW":"在 AUTO-MAS 中管理 BAAH 託管與帳號。","zh_CN":"在 AUTO-MAS 中管理 BAAH 托管与账号。","en":"Manage BAAH instances and accounts in AUTO-MAS.","ja":"AUTO-MAS で BAAH の実行設定とアカウントを管理します。"},
  "tags_i18n": {"de_DE":["Blue Archive", "Skriptadapter"],"sv_SE":["Blue Archive", "Skriptadapter"],"zh_TW":["蔚藍檔案","腳本轉接"],"zh_CN":["蔚蓝档案","脚本适配"],"en":["Blue Archive","Script adapter"],"ja":["ブルーアーカイブ","スクリプト"]}
}
-->

# AUTO-MAS BAAH Adapter

插件要求 AUTO-MAS 5.10.0-beta.2 或更高的 5.x 版本，并配套 BAAH 插件迁移后的宿主。从插件中心安装并启用即可。5.10.0-beta.1 用户继续使用该版内置的 BAAH 专项。已有 BAAH 托管随宿主升级接入，继续使用原账号、配置文件和备份。

新建托管时选中 BAAH 主程序并绑定模拟器。账号页可以选择已有配置，也可以生成一份推荐配置。推荐配置使用国服模板，在 BAAH 中核对区服和设备后，再在账号页选择这份文件。

## 发布

CI、演练和发布按插件声明的 `auto-mas-core` 依赖匹配主仓 SDK 标签。手动运行 `publish.yml` 可在 Windows 和 Linux 上严格验收，不会上传 PyPI。

默认分支推送和拉取请求都会构建 wheel 和源码包。维护者准备发版时，更新 `pyproject.toml` 的版本和 `CHANGELOG.md`，再推送与版本一致的 `v<版本>` 标签。`publish.yml` 会校验包元数据，并通过 GitHub 的 `pypi` 环境将同一批构建产物上传至 PyPI。
