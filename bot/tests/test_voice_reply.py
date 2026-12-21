"""Offline regression for text/voice reply delivery without importing bot startup."""
import ast
import asyncio
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

MAIN = Path(__file__).resolve().parents[1] / "main.py"


def load_sender(audio):
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    fn = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
              and node.name == "_send_reply_for_event")
    fallback = AsyncMock()
    synth = MagicMock(return_value=audio)
    scope = dict(asyncio=asyncio, uuid=uuid, Path=Path, Message=object,
                 FSInputFile=str, VOICE_REPLY_MODE="voice",
                 _answer_long=fallback, _tts_to_ogg_bytes=synth)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(MAIN), "exec"), scope)
    return scope["_send_reply_for_event"], synth, fallback


class VoiceReplyTests(unittest.IsolatedAsyncioTestCase):
    async def test_voice_input_returns_audio(self):
        sender, synth, fallback = load_sender(b"ogg")
        message = MagicMock(answer_voice=AsyncMock())
        await sender(message, "Привет", event_type="voice")
        synth.assert_called_once_with("Привет")
        message.answer_voice.assert_awaited_once()
        fallback.assert_not_awaited()

    async def test_text_input_stays_text(self):
        sender, synth, fallback = load_sender(b"ogg")
        message = MagicMock(answer_voice=AsyncMock())
        await sender(message, "Привет", event_type="text")
        synth.assert_not_called()
        message.answer_voice.assert_not_awaited()
        fallback.assert_awaited_once_with(message, "Привет")

    async def test_provider_failure_falls_back_to_text(self):
        sender, synth, fallback = load_sender(b"")
        message = MagicMock(answer_voice=AsyncMock())
        await sender(message, "Привет", event_type="voice")
        message.answer_voice.assert_not_awaited()
        fallback.assert_awaited_once_with(message, "Привет")

    async def test_long_voice_reply_preserves_full_text(self):
        sender, synth, fallback = load_sender(b"ogg")
        message = MagicMock(answer_voice=AsyncMock())
        reply = "а" * 901
        await sender(message, reply, event_type="voice")
        message.answer_voice.assert_awaited_once()
        fallback.assert_awaited_once_with(message, reply)
