from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from core.step.forward import AiocqhttpMessageEvent, AstrMessageEvent, ForwardStep, Plain


class ForwardStepTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.login = AsyncMock(return_value={"nickname": " DemoBot "})
        self.bot = SimpleNamespace(get_login_info=self.login)
        self.platform = Mock()
        self.platform.get_client.return_value = self.bot
        self.context = Mock()
        self.context.get_platform_inst.return_value = self.platform
        self.config = SimpleNamespace(
            forward=SimpleNamespace(node_name="", threshold=150), context=self.context
        )
        self.step = ForwardStep(self.config)

    async def node_name(self, bot_id="101", platform="qq-a", *, direct=False):
        event = Mock(spec=AiocqhttpMessageEvent if direct else AstrMessageEvent)
        event.get_platform_name.return_value = "aiocqhttp"
        event.get_platform_id.return_value = platform
        event.get_self_id.return_value = bot_id
        if direct:
            event.bot = self.bot
        ctx = SimpleNamespace(event=event, chain=[Plain("文" * 200)], bid=bot_id)
        await self.step.handle(ctx)
        return ctx.chain[0].nodes[0].name

    async def test_wakeup_then_direct(self):
        names = await self.node_name(), await self.node_name(direct=True)
        self.assertEqual(names, ("DemoBot", "DemoBot"))
        self.context.get_platform_inst.assert_called_once_with("qq-a")
        self.login.assert_awaited_once()

    async def test_direct_then_wakeup(self):
        names = await self.node_name(direct=True), await self.node_name()
        self.assertEqual(names, ("DemoBot", "DemoBot"))
        self.context.get_platform_inst.assert_not_called()
        self.login.assert_awaited_once()

    async def test_manual_name_takes_priority(self):
        self.config.forward.node_name = " 自定义 "
        self.step = ForwardStep(self.config)
        self.assertEqual(await self.node_name(), "自定义")
        self.assertEqual(await self.node_name(direct=True), "自定义")
        self.context.get_platform_inst.assert_not_called()
        self.login.assert_not_awaited()

    async def test_cache_is_scoped_to_platform_and_account(self):
        self.login.side_effect = [{"nickname": n} for n in ("甲", "乙", "丙")]
        self.assertEqual(await self.node_name(direct=True), "甲")
        self.assertEqual(await self.node_name(platform="qq-b", direct=True), "乙")
        self.assertEqual(await self.node_name(bot_id="102", direct=True), "丙")
        self.assertEqual(await self.node_name(), "甲")

    async def test_synthetic_id_does_not_share_names(self):
        self.login.side_effect = [
            {"user_id": 101, "nickname": "甲"},
            {"user_id": 102, "nickname": "乙"},
        ]
        self.assertEqual(await self.node_name("astrbot"), "甲")
        self.assertEqual(await self.node_name("astrbot"), "乙")

    async def test_wakeup_reuses_only_the_current_single_connection(self):
        self.bot._wsr_api_clients = {"101": object()}
        self.login.side_effect = [
            {"user_id": 101, "nickname": "甲"},
            {"user_id": 102, "nickname": "乙"},
        ]
        self.assertEqual(await self.node_name(direct=True), "甲")
        self.assertEqual(await self.node_name("AstrBot"), "甲")
        self.bot._wsr_api_clients = {"102": object()}
        self.assertEqual(await self.node_name("AstrBot"), "乙")
        self.login.assert_awaited_with(self_id="102")
        self.assertEqual(await self.node_name("102", direct=True), "乙")
        self.assertEqual(self.login.await_count, 2)

    async def test_wakeup_login_can_warm_a_real_accounts_cache(self):
        self.login.return_value = {"user_id": 101, "nickname": "甲"}
        self.assertEqual(await self.node_name("AstrBot"), "甲")
        self.assertEqual(await self.node_name(direct=True), "甲")
        self.login.assert_awaited_once()

    async def test_wakeup_does_not_guess_between_connections(self):
        self.bot._wsr_api_clients = {"101": object(), "102": object()}
        self.assertEqual(await self.node_name(direct=True), "DemoBot")
        self.assertEqual(await self.node_name("AstrBot"), "AstrBot")
        self.login.assert_awaited_once_with(self_id="101")

    async def test_wildcard_connection_requires_a_matching_login(self):
        self.bot._wsr_api_clients = {"*": object()}
        self.login.side_effect = [
            {"user_id": 102, "nickname": "乙"},
            {"nickname": "匿名"},
            {"user_id": 101, "nickname": "甲"},
        ]
        self.assertEqual(await self.node_name(direct=True), "AstrBot")
        self.login.assert_awaited_once_with()
        self.assertEqual(await self.node_name(), "AstrBot")
        self.assertEqual(await self.node_name(), "甲")
        self.assertEqual(await self.node_name(direct=True), "甲")
        self.assertEqual(self.login.await_count, 3)

    async def test_missing_adapter_does_not_poison_cache(self):
        self.context.get_platform_inst.return_value = None
        self.assertEqual(await self.node_name(), "AstrBot")
        self.assertEqual(await self.node_name(direct=True), "DemoBot")

    async def test_wakeup_needs_a_specific_platform(self):
        self.assertEqual(await self.node_name(platform=""), "AstrBot")
        self.context.get_platform_inst.assert_not_called()
        self.platform.get_client.side_effect = RuntimeError()
        self.assertEqual(await self.node_name(platform="qq-b"), "AstrBot")
        self.context.get_platform_inst.assert_called_once_with("qq-b")
        self.login.assert_not_awaited()

    async def test_lookup_failure_cools_down_one_account_then_recovers(self):
        self.login.side_effect = [
            RuntimeError("private"), {"nickname": "乙"}, {"nickname": "甲"},
        ]
        with patch("core.step.forward.monotonic", return_value=100) as clock, patch(
            "core.step.forward.logger.warning"
        ) as warning:
            self.assertEqual(await self.node_name(direct=True), "AstrBot")
            clock.return_value = 101
            self.assertEqual(await self.node_name(), "AstrBot")
            self.login.assert_awaited_once()
            warning.assert_called_once()
            self.assertNotIn("private", str(warning.call_args))
            self.assertEqual(await self.node_name("102", direct=True), "乙")
            clock.return_value = 130
            self.assertEqual(await self.node_name(), "甲")
            self.assertEqual(await self.node_name(direct=True), "甲")
            self.assertEqual(self.login.await_count, 3)

    async def test_empty_lookup_is_retried(self):
        failures = [None, {"nickname": " "}, {"nickname": ["甲"]}]
        self.login.side_effect = [*failures, {"nickname": "甲"}]
        for _ in failures:
            self.assertEqual(await self.node_name(direct=True), "AstrBot")
        self.assertEqual(await self.node_name(direct=True), "甲")

    async def test_mismatched_login_id_does_not_override_real_account(self):
        self.login.side_effect = [
            {"user_id": 102, "nickname": "乙"},
            {"user_id": 101, "nickname": "甲"},
        ]
        self.assertEqual(await self.node_name(direct=True), "AstrBot")
        self.assertEqual(await self.node_name(direct=True), "甲")
