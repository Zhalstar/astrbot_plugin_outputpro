import time
from collections import OrderedDict, deque

from ..config import PluginConfig
from ..model import OutContext, StepName, StepResult
from .base import BaseStep


class BlockStep(BaseStep):
    name = StepName.BLOCK

    def __init__(self, config: PluginConfig):
        super().__init__(config)
        self.cfg = config.block
        self._private_histories: OrderedDict[tuple[str, str, str], deque[str]] = OrderedDict()

    def _history(self, ctx: OutContext) -> deque[str] | None:
        if not self.cfg.block_reread or not ctx.plain.strip():
            return None
        if ctx.gid:
            return ctx.group.bot_msgs
        if not ctx.uid:
            return None

        # 私聊按平台实例、机器人和用户隔离，限制长期运行时的缓存占用。
        key = (ctx.event.get_platform_id(), ctx.bid, ctx.uid)
        if key not in self._private_histories:
            if len(self._private_histories) >= 1024:
                self._private_histories.popitem(last=False)
            self._private_histories[key] = deque(maxlen=ctx.group.bot_msgs.maxlen)
        self._private_histories.move_to_end(key)
        return self._private_histories[key]

    # ================== 各类拦截 ==================

    async def _block_timeout(self, ctx: OutContext) -> StepResult | None:
        if self.cfg.timeout > 0 and int(time.time()) - ctx.timestamp > self.cfg.timeout:
            ctx.event.set_result(ctx.event.plain_result(""))
            return StepResult(abort=True, msg=f"已拦截超时消息: {ctx.plain}")

    async def _block_reread(self, ctx: OutContext) -> StepResult | None:
        history = self._history(ctx)
        if history is not None and ctx.plain in history:
            ctx.event.set_result(ctx.event.plain_result(""))
            return StepResult(abort=True, msg=f"已拦截流口水消息: {ctx.plain}")

    async def _block_words(self, ctx: OutContext) -> StepResult | None:
        for word in self.cfg.block_words:
            if word in ctx.plain:
                ctx.event.set_result(ctx.event.plain_result(""))
                return StepResult(
                    abort=True,
                    msg=f"已拦截人机话术: {ctx.plain}",
                )

    # ================== 主入口 ==================

    async def handle(self, ctx: OutContext) -> StepResult:
        for checker in (
            self._block_timeout,
            self._block_reread,
            self._block_words,
        ):
            result = await checker(ctx)
            if result is not None:
                return result

        if ctx.is_llm and (history := self._history(ctx)) is not None:
            history.append(ctx.plain)

        return StepResult()
