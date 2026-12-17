"""Тесты маршрутизации анкеты и конфигурации топика."""
import os
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from telegram.error import BadRequest
from telegram.ext import ConversationHandler

BOT_PATH = Path(__file__).resolve().with_name("telegram_bot.py")
TEST_ENV = {
    "TELEGRAM_BOT_TOKEN": "123456:test-token",
    "TELEGRAM_BOT_ADMIN_CHAT_ID": "-1001234567890",
}


class AdminThreadConfigTest(unittest.TestCase):
    def test_valid_positive_ids(self):
        for value, expected in (("17", 17), (" 203 ", 203)):
            with self.subTest(value=value):
                with mock.patch.dict(os.environ, {
                    **TEST_ENV, "TELEGRAM_BOT_ADMIN_THREAD_ID": value,
                }, clear=True):
                    self.assertEqual(runpy.run_path(str(BOT_PATH))["ADMIN_THREAD_ID"], expected)

    def test_missing_or_empty_id(self):
        for value in (None, "", "  "):
            with self.subTest(value=value):
                env = TEST_ENV.copy()
                if value is not None:
                    env["TELEGRAM_BOT_ADMIN_THREAD_ID"] = value
                with mock.patch.dict(os.environ, env, clear=True):
                    self.assertIsNone(runpy.run_path(str(BOT_PATH))["ADMIN_THREAD_ID"])

    def test_invalid_id_aborts_before_polling(self):
        for value in ("abc", "0", "-1", "1.2", "+1", "1_2"):
            with self.subTest(value=value):
                with mock.patch.dict(os.environ, {
                    **TEST_ENV, "TELEGRAM_BOT_ADMIN_THREAD_ID": value,
                }, clear=True), mock.patch("telegram.ext.ApplicationBuilder") as builder:
                    with self.assertLogs("__main__", level="CRITICAL") as logs:
                        with self.assertRaises(SystemExit) as exc:
                            runpy.run_path(str(BOT_PATH), run_name="__main__")
                    self.assertEqual(exc.exception.code, 1)
                    self.assertIn("TELEGRAM_BOT_ADMIN_THREAD_ID", logs.output[0])
                    builder.assert_not_called()


class QuestionnaireDeliveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.query = SimpleNamespace(
            answer=mock.AsyncMock(),
            data="text",
            edit_message_text=mock.AsyncMock(),
            message=SimpleNamespace(chat_id=1234),
        )
        self.context = SimpleNamespace(
            bot=SimpleNamespace(send_message=mock.AsyncMock()),
            user_data={"fio": "Тестовый турист", "email": "tourist@example.com"},
        )
        self.send_message = self.context.bot.send_message

    async def complete_questionnaire(self, thread_value):
        env = TEST_ENV.copy()
        if thread_value is not None:
            env["TELEGRAM_BOT_ADMIN_THREAD_ID"] = thread_value
        with mock.patch.dict(os.environ, env, clear=True):
            bot = runpy.run_path(str(BOT_PATH))
        expected_summary = bot["get_answers"]({
            **self.context.user_data, "discuss_format": "✍️  Текст",
        })

        result = await bot["discuss_format_cb"](
            SimpleNamespace(callback_query=self.query), self.context,
        )
        self.assertEqual(result, ConversationHandler.END)
        self.query.answer.assert_awaited_once_with()
        self.query.edit_message_text.assert_awaited_once_with("Выбрано: ✍️  Текст")
        return expected_summary

    def assert_delivery(self, summary, thread_id):
        self.assertEqual(self.send_message.await_args_list, [
            mock.call(
                chat_id=1234,
                text="🎉  Анкета заполнена! Большое спасибо!\n\n"
                     "Мы получили ваши ответы и свяжемся с вами в ближайшее время "
                     "для подбора идеального варианта отдыха 🌴✈️",
            ),
            mock.call(
                chat_id=TEST_ENV["TELEGRAM_BOT_ADMIN_CHAT_ID"],
                text=summary,
                message_thread_id=thread_id,
            ),
        ])

    async def test_sends_to_configured_topic_and_keeps_user_confirmation(self):
        for thread_id in (17, 203):
            with self.subTest(thread_id=thread_id):
                summary = await self.complete_questionnaire(str(thread_id))
                self.assert_delivery(summary, thread_id)
                self.send_message.reset_mock()
                self.query.answer.reset_mock()
                self.query.edit_message_text.reset_mock()

    async def test_sends_to_admin_chat_when_topic_is_unset_or_empty(self):
        for value in (None, ""):
            with self.subTest(value=value):
                summary = await self.complete_questionnaire(value)
                self.assert_delivery(summary, None)
                self.send_message.reset_mock()
                self.query.answer.reset_mock()
                self.query.edit_message_text.reset_mock()

    async def test_logs_rejection_without_payload_or_fallback(self):
        self.send_message.side_effect = [
            None,
            BadRequest("Топик недоступен для tourist@example.com"),
        ]
        with self.assertLogs("<run_path>", level="ERROR") as logs:
            summary = await self.complete_questionnaire("17")

        self.assert_delivery(summary, 17)
        self.assertIn("chat_id=-1001234567890", logs.output[0])
        self.assertIn("message_thread_id=17", logs.output[0])
        self.assertIn("BadRequest", logs.output[0])
        self.assertNotIn("tourist@example.com", logs.output[0])
