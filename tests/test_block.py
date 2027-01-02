from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock

from core.model import GroupState
from core.step.block import BlockStep


class BlockStepTests(IsolatedAsyncioTestCase):
    def setUp(self):
        config = SimpleNamespace(timeout=0, block_reread=True, block_words=[])
        self.step = BlockStep(SimpleNamespace(block=config))

    async def blocked(self, group, text, uid="1", bid="bot", platform="qq"):
        event = Mock()
        event.get_platform_id.return_value = platform
        ctx = SimpleNamespace(
            group=group, gid=group.gid, uid=uid, bid=bid, plain=text, is_llm=True, event=event
        )
        result = await self.step.handle(ctx)
        self.assertEqual(event.set_result.called, result.abort)
        return result.abort

    async def test_private_replies_do_not_share_history(self):
        group = GroupState(gid="")
        self.assertFalse(await self.blocked(group, "晚安", "1"))
        self.assertFalse(await self.blocked(group, "晚安", "2"))
        self.assertTrue(await self.blocked(group, "晚安", "1"))
        self.assertTrue(await self.blocked(group, "晚安", "2"))
        self.assertFalse(group.bot_msgs)

    async def test_private_history_is_scoped_to_bot_and_platform(self):
        group = GroupState(gid="")
        self.assertFalse(await self.blocked(group, "晚安"))
        self.assertFalse(await self.blocked(group, "晚安", bid="another"))
        self.assertFalse(await self.blocked(group, "晚安", platform="other"))

    async def test_private_history_expires_after_five_replies(self):
        group = GroupState(gid="")
        for i in range(6):
            self.assertFalse(await self.blocked(group, str(i)))
        self.assertFalse(await self.blocked(group, "0"))

    async def test_disabled_dedup_and_missing_sender(self):
        group = GroupState(gid="")
        for _ in range(2):
            self.assertFalse(await self.blocked(group, "晚安", uid=""))
        self.step.cfg.block_reread = False
        for _ in range(2):
            self.assertFalse(await self.blocked(group, "晚安"))

    async def test_private_media_does_not_evict_text(self):
        group = GroupState(gid="")
        self.assertFalse(await self.blocked(group, "早"))
        for text in ("", " ", "", " ", "", " "):
            self.assertFalse(await self.blocked(group, text))
        self.assertTrue(await self.blocked(group, "早"))

    async def test_non_text_replies_are_not_duplicates(self):
        group = GroupState(gid="123")
        for text in ("", "", " ", " "):
            self.assertFalse(await self.blocked(group, text))
        self.assertFalse(group.bot_msgs)

    async def test_group_text_still_deduplicated(self):
        group = GroupState(gid="123")
        self.assertFalse(await self.blocked(group, "晚安"))
        self.assertTrue(await self.blocked(group, "晚安"))

    async def test_private_block_words_still_apply(self):
        self.step.cfg.block_words = ["blocked"]
        self.assertTrue(await self.blocked(GroupState(gid=""), "blocked"))
