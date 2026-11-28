#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team

#   This file is part of AUTO-MAS.

#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of
#   the License, or (at your option) any later version.

#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See
#   the GNU Affero General Public License for more details.

#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.

#   Contact: DLmaster_361@163.com

"""BAAH 控制器。

按账号逐个拉起 BAAH 自动代理任务，结束时统一组装任务报告并推送。
"""

import asyncio
import shutil
from contextlib import ExitStack
from datetime import datetime

from auto_mas_core import UserExpander
from auto_mas_core.host import core_notify_report as _node_report
from auto_mas_core.host.config import config_manager
from auto_mas_core.host.core import Notify, Publisher
from auto_mas_core.host.core_script_update import (
    ScriptUpdateRequest,
    auto_recover_script_install,
    run_managed_script_install,
    run_script_update_with_safe_fallback,
)
from auto_mas_core.host.core_script_update_recovery import DownloadRetryFailed
from auto_mas_core.host.core_ws import protocol
from auto_mas_core.host.models_notification_report import (
    TaskResultReport,
    UserReportText,
)
from auto_mas_core.host.models_schema import WSTaskNoticeData
from auto_mas_core.host.services import script_install
from auto_mas_core.host.services_script_install_backup import ManagedInstallBackup
from auto_mas_core.host.task_emulator_core import close_emulator
from auto_mas_core.host.task_game import game_device_id, game_target_id
from auto_mas_core.host.task_run_flow import point
from auto_mas_core.host.utils import (
    LOG_TYPE_ERROR,
    get_logger,
    log_box,
    update_files,
)
from auto_mas_core.host.utils_common_fluxdown_cli import FluxdownCancelUnconfirmed

from .auto_proxy import AutoProxyTask
from .config import BAAHConfig
from .tools import program_update
from .tools.managed_recovery import (
    BAAHInstallAdapter,
    acknowledge_stale_transaction,
    cleanup_original_receipts,
    inspect_stale_transaction,
    receipt_backup_path,
    snapshot_original_receipts,
)

logger = get_logger("BAAH 调度器")


class BAAHExpander(UserExpander[BAAHConfig]):
    """持有整轮安装目录锁，在宿主选定的设备逐个执行账号。"""

    # 原生专项先检查程序路径与绑定，再申请游戏实例。
    defer_game_session = True

    def __init__(self, script, config):
        super().__init__(script, config)
        self._installation_ready = False
        self._install_access = ExitStack()
        self._directory_lock = None
        self._report_entries: dict[str, list[log_box.LogEntry]] = {}

    def can_run_user(self, entry) -> bool:
        return super().can_run_user(entry) and entry.Info.RemainedDay != 0

    async def check(self) -> str | None:
        script_config = self.script_config
        if game_target_id(script_config) == "-" or game_device_id(script_config) in [
            "",
            "-",
        ]:
            return "未完成模拟器配置, 请检查托管配置中的模拟器设置！"

        ## 程序目录、配置目录与日志目录都由 BAAHPath 派生，只需校验它
        path = script_config.Script.BAAHPath
        if path is None:
            return "未填写 BAAH 主程序路径, 请检查托管配置中的主程序路径设置！"
        if not path.is_file():
            directory = script_install.workspace(path.parent)
            receipt = script_install.record_path(path.parent, "installed.json")
            if not (directory / "transaction.json").is_file() and not receipt.is_file():
                return "BAAH 主程序不存在，且没有可信的中断安装记录，请检查安装路径"

        return None

    async def prepare(self) -> None:
        self.begin_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        await self.select_game_session()
        await self._select_runnable_users()
        await self._prepare_script_update()
        self._installation_ready = True

    async def _select_runnable_users(self) -> None:
        """按运行时账号顺序保留本次选中且可运行的账号，沿用节点及其运行参数。"""
        users = self.script_info.users
        selected = {user.info.user_id: uid for uid, user in users.items()}
        order = [
            selected[str(uid)]
            for uid, entry in self.script_config.users.items()
            if str(uid) in selected and self.can_run_user(entry)
        ]
        previous = list(users.keys())
        if order != previous:
            for uid in set(previous).difference(order):
                users.remove(uid)
            users.set_order(order)
            await users.commit()

    def build_worker(self, user, config):
        worker = AutoProxyTask(self, user, config)
        self._report_entries[user.info.user_id] = worker.push_log
        return worker

    async def _prepare_script_update(self) -> None:
        root = self.script_config.Script.BAAHPath.parent
        lock = update_files.directory_lock(root.resolve())
        await lock.acquire()
        self._directory_lock = lock
        self._install_access.enter_context(script_install.installation_access(root))
        request = ScriptUpdateRequest(self.script_info.info.script_id, "BAAH")
        backup = ManagedInstallBackup(
            root, script_id=request.script_id, script_type="BAAH"
        )
        # 原生事务未完成时不能通过清除 journal 绕过正在使用的备份。
        try:
            await script_install.run_worker(
                script_install.recover_install,
                root,
                lambda: program_update.assert_idle(root),
            )
        except (script_install.InstallUnsafeError, OSError, ValueError):
            marker = script_install.workspace(root) / "transaction.json"
            if marker.is_symlink() or not marker.is_file():
                raise

            async def retry_native_rollback():
                await script_install.run_worker(
                    script_install.recover_install,
                    root,
                    lambda: program_update.assert_idle(root),
                )

            outcome = await auto_recover_script_install(
                request,
                install_root=root,
                inspect=lambda: inspect_stale_transaction(root),
                acknowledge=lambda: acknowledge_stale_transaction(root),
                reinstall=retry_native_rollback,
            )
            await self.script_info.set_log(
                f"BAAH 原生安装事务由公共入口恢复：{outcome}"
            )
        # 检查旧安装不写目录，可以保留 BAAH 内置的 adb server。
        await asyncio.to_thread(
            program_update.assert_idle, root, allow_background_adb=True
        )

        if backup.read() is not None:
            adapter = BAAHInstallAdapter(root, self.script_config)
            result = await run_managed_script_install(
                request,
                install_root=root,
                inspect=adapter.inspect,
                acknowledge=adapter.acknowledge,
                install=adapter.install,
                ensure_idle=adapter.ensure_idle,
                after_rollback=adapter.after_rollback,
            )
            await script_install.run_worker(cleanup_original_receipts, root)
            await self.script_info.set_log(f"BAAH 上次安装恢复：{result}")
            return

        try:
            await program_update.confirm_current_install(root)
            if receipt_backup_path(root).exists():
                await script_install.run_worker(cleanup_original_receipts, root)
        except (script_install.InstallUnsafeError, OSError, ValueError) as error:
            # 损坏本体只能在已核验的 MAS 安装身份下自动完整重装。
            receipt = script_install.record_path(root, "installed.json")
            if receipt.is_symlink() or not receipt.is_file():
                raise script_install.InstallUnsafeError(
                    "BAAH 原安装不完整且缺少可信回执，不能自动修复"
                ) from error
            snapshot = receipt.read_bytes()
            program_update.verify_recovery_receipt(root, snapshot)
            adapter = BAAHInstallAdapter(
                root, self.script_config, recovery_receipt=snapshot
            )
            result = await auto_recover_script_install(
                request,
                install_root=root,
                inspect=adapter.inspect,
                acknowledge=adapter.acknowledge,
                reinstall=adapter.install,
            )
            await self.script_info.set_log(f"BAAH 自动修复：{result}")
            return

        if self.script_config.Update.TakeoverEnabled:

            async def progress(downloaded: int, total: int, speed: float) -> None:
                await self.script_info.set_log(
                    f"BAAH 下载：{downloaded / 1024**2:.1f} / {total / 1024**2:.1f} MB"
                )

            async def prepare():
                try:
                    return await program_update.prepare_update(
                        root, self.script_config, progress=progress
                    )
                except (script_install.InstallUnsafeError, FluxdownCancelUnconfirmed):
                    point(self, "script_update", state="failed")
                    raise
                except Exception as error:
                    point(self, "script_update", state="failed", key="download")
                    raise DownloadRetryFailed(
                        source="BAAH GitHub/MirrorChyan",
                        reason=f"BAAH 更新准备失败（{type(error).__name__}）",
                    ) from error

            point(self, "script_update")
            candidate = await run_script_update_with_safe_fallback(
                request,
                prepare,
                root,
                BAAHInstallAdapter(root, self.script_config).inspect,
            )
            if isinstance(candidate, program_update.PreparedUpdate):
                adapter = BAAHInstallAdapter(
                    root, self.script_config, prepared=candidate
                )
                await script_install.run_worker(snapshot_original_receipts, root)
                try:
                    result = await run_managed_script_install(
                        request,
                        install_root=root,
                        inspect=adapter.inspect,
                        acknowledge=adapter.acknowledge,
                        install=adapter.install,
                        ensure_idle=adapter.ensure_idle,
                        after_rollback=adapter.after_rollback,
                    )
                except Exception:
                    point(self, "script_update", state="failed")
                    raise
                finally:
                    await adapter.ensure_idle()
                    if candidate.archive.parent.exists():
                        shutil.rmtree(candidate.archive.parent)
                    if backup.read() is None:
                        await script_install.run_worker(cleanup_original_receipts, root)
                point(
                    self,
                    "script_update",
                    key=result,
                    state="failed" if result == "old_version" else "succeeded",
                )
            else:
                await program_update.confirm_current_install(root)
                result = candidate or "BAAH 当前无需更新"
                if candidate is None:
                    point(self, "script_update", state="succeeded", key="UpToDate")
            await self.script_info.set_log(str(result))

    async def finish(self) -> None:
        try:
            if not self._installation_ready:
                return
            await close_emulator(self)
            await config_manager.flush()
            users = tuple(self.script_info.users.values())
            uncompleted = sum(user.status in {"异常", "等待"} for user in users)
            rows = []
            for user in users:
                entries = [
                    entry
                    for entry in self._report_entries.get(user.info.user_id, ())
                    if entry.log_type != LOG_TYPE_ERROR or uncompleted > 0
                ]
                details = tuple(_node_report.render_aggregate_push_log(entries))
                user.set_completion_details(details)
                rows.append(
                    UserReportText(
                        name=user.name, result=user.result, detail_lines=details
                    )
                )
            content = _node_report.render_user_result_text(rows)
            if content:
                await self.script_info.set_log(
                    f"{self.script_info.log}\n{content}"
                    if self.script_info.log
                    else content
                )
            script_name = self.script_info.name or "空白"
            title = (
                f"{datetime.now().strftime('%m-%d')} | {script_name}的自动代理任务报告"
            )
            report = TaskResultReport.from_message(
                {
                    "title": "自动代理任务报告",
                    "script_name": script_name,
                    "start_time": self.begin_time,
                    "end_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "completed_count": sum(user.status == "完成" for user in users),
                    "uncompleted_count": uncompleted,
                    "result": content,
                }
            )
            try:
                await Notify.push_proxy_result(
                    title=title, report=report, task_info=self.task_info
                )
            except Exception as error:
                logger.opt(exception=True).warning(f"推送代理结果时出现异常: {error}")
                await Publisher.send(
                    id=self.task_info.task_id,
                    type=protocol.TASK_NOTICE,
                    data=WSTaskNoticeData(
                        level="error", message=f"推送代理结果时出现异常: {error}"
                    ),
                )
        finally:
            try:
                self._install_access.close()
            finally:
                if self._directory_lock is not None:
                    self._directory_lock.release()
                    self._directory_lock = None

    async def on_crash(self, exc: BaseException) -> None:
        await super().on_crash(exc)
        await Publisher.send(
            id=self.task_info.task_id,
            type=protocol.TASK_NOTICE,
            data=WSTaskNoticeData(level="error", message=f"BAAH 任务出现异常: {exc}"),
        )
