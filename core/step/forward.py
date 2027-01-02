from time import monotonic

from astrbot.api import logger
from astrbot.core.message.components import (
    Node,
    Nodes,
    Plain,
    Reply,
)
from astrbot.core.platform.astr_message_event import AstrMessageEvent
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)

from ..config import PluginConfig
from ..model import OutContext, StepName, StepResult
from .base import BaseStep


class ForwardStep(BaseStep):
    name = StepName.FORWARD

    def __init__(self, config: PluginConfig):
        super().__init__(config)
        self.cfg = config.forward
        self._configured_node_name: str = str(self.cfg.node_name or "").strip()
        self._bot_name_cache: dict[tuple[str, str], str] = {}
        self._retry_after: dict[tuple[str, str], float] = {}
        self._tg_single_message_limit = 3500

    async def _ensure_node_name(self, event: AstrMessageEvent) -> str:
        if self._configured_node_name:
            return self._configured_node_name

        platform_id = event.get_platform_id()
        bot_id = str(event.get_self_id() or "").strip()
        # 无来源事件的 AgentWakeupEvent 使用共享占位符，不能作为账号缓存。
        if bot_id.lower() == "astrbot":
            bot_id = ""
        if cached := self._bot_name_cache.get((platform_id, bot_id)):
            return cached

        try:
            if isinstance(event, AiocqhttpMessageEvent):
                bot = event.bot
            else:
                if not platform_id:
                    return "AstrBot"
                platform = self.plugin_config.context.get_platform_inst(platform_id)
                if platform is None:
                    return "AstrBot"
                bot = platform.get_client()
        except Exception:
            return "AstrBot"

        # aiocqhttp 同一平台可以连接多个账号，只有唯一连接才能确定唤醒事件的账号。
        clients = getattr(bot, "_wsr_api_clients", None)
        wildcard = isinstance(clients, dict) and clients.keys() == {"*"}
        if not bot_id and isinstance(clients, dict) and clients:
            if len(clients) != 1:
                return "AstrBot"
            connected_id = str(next(iter(clients))).strip()
            if connected_id.isdecimal():
                bot_id = connected_id
                if cached := self._bot_name_cache.get((platform_id, bot_id)):
                    return cached

        cache_key = (platform_id, bot_id)
        if monotonic() < self._retry_after.get(cache_key, 0):
            return "AstrBot"
        try:
            # 通配连接无法用账号路由，改在响应中核对登录账号。
            routing = {"self_id": bot_id} if bot_id and not wildcard else {}
            info = await bot.get_login_info(**routing)
        except Exception as exc:
            self._retry_after[cache_key] = monotonic() + 30
            logger.warning(f"转发昵称查询失败（{type(exc).__name__}），30 秒后重试")
            return "AstrBot"
        self._retry_after.pop(cache_key, None)
        if not isinstance(info, dict):
            return "AstrBot"
        nickname = info.get("nickname")
        login_id = str(info.get("user_id") or "").strip()
        if wildcard and not login_id.isdecimal():
            return "AstrBot"
        if not isinstance(nickname, str) or not (node_name := nickname.strip()):
            return "AstrBot"
        if bot_id and login_id and bot_id != login_id:
            return "AstrBot"
        account = bot_id or login_id
        if platform_id and account and account.lower() != "astrbot":
            self._bot_name_cache[(platform_id, account)] = node_name
        return node_name

    def _tg_utf16_len(self, text: str) -> int:
        if not text:
            return 0
        return len(text.encode("utf-16-le")) // 2

    def _tg_split_by_utf16(self, text: str, max_len: int) -> list[str]:
        if not text:
            return [""]
        if max_len <= 0:
            return [text]
        chunks = []
        buf = []
        buf_len = 0
        for ch in text:
            ch_len = self._tg_utf16_len(ch)
            if buf and buf_len + ch_len > max_len:
                chunks.append("".join(buf))
                buf = [ch]
                buf_len = ch_len
            else:
                buf.append(ch)
                buf_len += ch_len
        if buf:
            chunks.append("".join(buf))
        return chunks

    async def _send_tg_expandable_blocks(
        self, event: AstrMessageEvent, messages: list[str]
    ) -> bool:
        from telegram import MessageEntity
        from telegram.ext import ExtBot

        if not messages:
            return False

        tg_bot = getattr(event, "client", None)
        if not tg_bot or not isinstance(tg_bot, ExtBot):
            return False

        chat_id = str(event.get_group_id() or event.get_sender_id())
        message_thread_id = None

        if "#" in chat_id:
            chat_id, thread = chat_id.split("#", 1)
            if thread.isdigit():
                message_thread_id = int(thread)

        max_len = max(200, int(self._tg_single_message_limit))
        groups = []

        def flush_group(text: str, entities: list[MessageEntity]):
            if not text:
                return
            groups.append((text, entities))

        current_text = ""
        current_entities: list[MessageEntity] = []
        current_len = self._tg_utf16_len(current_text)

        expanded_blocks = []
        for block in messages:
            block = (block or "").strip()
            if not block:
                continue
            if self._tg_utf16_len(block) > max_len:
                expanded_blocks.extend(self._tg_split_by_utf16(block, max_len))
            else:
                expanded_blocks.append(block)

        for block in expanded_blocks:
            block = (block or "").strip()
            if not block:
                continue
            if not current_text:
                current_text = block
                current_entities = [
                    MessageEntity(
                        type="expandable_blockquote",
                        offset=0,
                        length=self._tg_utf16_len(block),
                    )
                ]
                current_len = self._tg_utf16_len(block)
                continue
            prefix = "\n\n"
            add_text = prefix + block
            add_len = self._tg_utf16_len(add_text)
            if current_len + add_len > max_len:
                flush_group(current_text, current_entities)
                current_text = block
                current_entities = [
                    MessageEntity(
                        type="expandable_blockquote",
                        offset=0,
                        length=self._tg_utf16_len(block),
                    )
                ]
                current_len = self._tg_utf16_len(block)
                continue
            offset = self._tg_utf16_len(current_text + prefix)
            current_text += add_text
            current_entities.append(
                MessageEntity(
                    type="expandable_blockquote",
                    offset=offset,
                    length=self._tg_utf16_len(block),
                )
            )
            current_len += add_len

        flush_group(current_text, current_entities)

        sent = 0
        for text, entities in groups:
            await tg_bot.send_message(
                chat_id=chat_id,
                text=text,
                entities=entities or None,
                message_thread_id=message_thread_id,
                parse_mode=None,
            )
            sent += 1
        return sent > 0

    async def handle(self, ctx: OutContext) -> StepResult:
        if (
            ctx.chain
            and isinstance(ctx.chain[-1], Plain)
            and len(ctx.chain[-1].text) > self.cfg.threshold
        ):
            platform_name = ctx.event.get_platform_name()

            if platform_name == "aiocqhttp":
                content = [
                    component
                    for component in ctx.chain
                    if not isinstance(component, Reply)
                ]
                nodes = Nodes([])
                name = await self._ensure_node_name(ctx.event)
                uin = str(ctx.event.get_self_id() or ctx.bid)
                nodes.nodes.append(Node(uin=uin, name=name, content=content))
                ctx.chain[:] = [nodes]
                return StepResult(msg="已将消息转换为转发节点")

            elif platform_name == "telegram":
                text = ctx.chain[-1].text
                messages = self._tg_split_by_utf16(text, self._tg_single_message_limit)
                success = await self._send_tg_expandable_blocks(ctx.event, messages)
                if success:
                    ctx.event.stop_event()
                    ctx.chain.clear()
                    return StepResult(msg="已使用 Telegram 折叠引用发送")

        return StepResult()
