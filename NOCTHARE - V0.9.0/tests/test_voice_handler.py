from unittest import TestCase
from unittest.mock import MagicMock, patch

import noct.voice_handler as voice_module
from noct.voice_handler import VoiceHandler


class _DummyConsole:
    def print(self, *args, **kwargs):
        pass


class VoiceHandlerSpeechTests(TestCase):
    def setUp(self) -> None:
        self.console_patch = patch.object(voice_module, "console", _DummyConsole())
        self.console_patch.start()

    def tearDown(self) -> None:
        self.console_patch.stop()

    def _make_handler(self) -> VoiceHandler:
        handler = VoiceHandler.__new__(VoiceHandler)
        handler.allow_remote_stt = False
        handler.recognizer = None
        handler.microphone = None
        handler.tts_engine = None
        return handler

    def test_speak_uses_local_engine(self) -> None:
        handler = self._make_handler()
        fake_engine = MagicMock()
        handler.tts_engine = fake_engine

        handler.speak("hello there", show_text=False)

        fake_engine.say.assert_called_once_with("hello there")
        fake_engine.runAndWait.assert_called_once()

    def test_speak_initializes_engine_when_missing(self) -> None:
        handler = self._make_handler()
        handler.tts_engine = None

        with patch.object(handler, "_init_local_tts") as init_local:
            handler.speak("needs init", show_text=False)

        init_local.assert_called_once()

    def test_speak_local_releases_engine_on_error(self) -> None:
        handler = self._make_handler()
        fake_engine = MagicMock()
        fake_engine.runAndWait.side_effect = RuntimeError("boom")
        handler.tts_engine = fake_engine

        handler._speak_local("err text")

        self.assertIsNone(handler.tts_engine)

