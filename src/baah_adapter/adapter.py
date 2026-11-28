"""BAAH 专项的运行、恢复和编辑入口。"""

from auto_mas_core import ScriptAdapterPlugin, ScriptTypeDecl, TaskMode
from fastapi import APIRouter

from .api import router as config_router
from .config import BAAHConfig, BAAHUserConfig
from .expander import BAAHExpander
from .tools.restore_service import RESTORE_POOLS

router = APIRouter()
router.include_router(config_router, prefix="/api/scripts/baah", tags=["脚本管理"])
router.include_router(
    config_router, prefix="/api/plugin/baah_adapter", include_in_schema=False
)


class BAAHAdapter(ScriptAdapterPlugin):
    script_type_key = "BAAH"
    api_router = router
    decl = ScriptTypeDecl(
        script_type=BAAHConfig,
        user_type=BAAHUserConfig,
        expander_class=BAAHExpander,
        supported_modes=(TaskMode.AUTO_PROXY,),
        activity_game="bluearchive",
        game_kinds=("emulator",),
        restore_pools=tuple(RESTORE_POOLS),
    )
