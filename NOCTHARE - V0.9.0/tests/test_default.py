from pathlib import Path
from unittest.mock import MagicMock, patch

import typer
from typer.testing import CliRunner

from noct import config, main
from noct.__version__ import __version__
from noct.role import DefaultRoles, SystemRole

from .utils import app, cmd_args, comp_args, mock_comp, runner

role = SystemRole.get(DefaultRoles.DEFAULT.value)
cfg = config.cfg


@patch("noct.handlers.handler.completion")
def test_default(completion):
    completion.return_value = mock_comp("Prague")

    args = {"prompt": "capital of the Czech Republic?"}
    result = runner.invoke(app, cmd_args(**args))

    completion.assert_called_once_with(**comp_args(role, **args))
    assert result.exit_code == 0
    assert "Prague" in result.output


@patch("noct.handlers.handler.completion")
def test_default_stdin(completion):
    completion.return_value = mock_comp("Prague")

    stdin = "capital of the Czech Republic?"
    result = runner.invoke(app, cmd_args(), input=stdin)

    completion.assert_called_once_with(**comp_args(role, stdin))
    assert result.exit_code == 0
    assert "Prague" in result.output


@patch("rich.console.Console.print")
@patch("noct.handlers.handler.completion")
def test_show_chat_use_markdown(completion, console_print):
    completion.return_value = mock_comp("ok")
    chat_name = "_test"
    chat_path = Path(cfg.get("CHAT_CACHE_PATH")) / chat_name
    chat_path.unlink(missing_ok=True)

    args = {"prompt": "my number is 2", "--chat": chat_name}
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 0
    assert chat_path.exists()

    result = runner.invoke(app, ["--show-chat", chat_name])
    assert result.exit_code == 0
    console_print.assert_called()


@patch("rich.console.Console.print")
@patch("noct.handlers.handler.completion")
def test_show_chat_no_use_markdown(completion, console_print):
    completion.return_value = mock_comp("ok")
    chat_name = "_test"
    chat_path = Path(cfg.get("CHAT_CACHE_PATH")) / chat_name
    chat_path.unlink(missing_ok=True)

    # Flag '--code' doesn't use markdown
    args = {"prompt": "my number is 2", "--chat": chat_name, "--code": True}
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 0
    assert chat_path.exists()

    result = runner.invoke(app, ["--show-chat", chat_name, "--no-md"])
    assert result.exit_code == 0
    console_print.assert_not_called()


@patch("noct.handlers.handler.completion")
def test_default_chat(completion):
    completion.side_effect = [mock_comp("ok"), mock_comp("4")]
    chat_name = "_test"
    chat_path = Path(cfg.get("CHAT_CACHE_PATH")) / chat_name
    chat_path.unlink(missing_ok=True)

    args = {"prompt": "my number is 2", "--chat": chat_name}
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 0
    assert "ok" in result.output
    assert chat_path.exists()

    args["prompt"] = "my number + 2?"
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 0
    assert "4" in result.output

    expected_messages = [
        {"role": "system", "content": role.role},
        {"role": "user", "content": "my number is 2"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "my number + 2?"},
        {"role": "assistant", "content": "4"},
    ]
    expected_args = comp_args(role, "", messages=expected_messages)
    completion.assert_called_with(**expected_args)
    assert completion.call_count == 2

    result = runner.invoke(app, ["--list-chats"])
    assert result.exit_code == 0
    assert "_test" in result.output

    result = runner.invoke(app, ["--show-chat", chat_name])
    assert result.exit_code == 0
    assert "my number is 2" in result.output
    assert "ok" in result.output
    assert "my number + 2?" in result.output
    assert "4" in result.output

    args["--shell"] = True
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 2
    assert "Error" in result.output

    args["--code"] = True
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 2
    assert "Error" in result.output
    chat_path.unlink()


@patch("noct.handlers.handler.completion")
def test_default_repl(completion):
    completion.side_effect = [mock_comp("ok"), mock_comp("8")]
    chat_name = "_test"
    chat_path = Path(cfg.get("CHAT_CACHE_PATH")) / chat_name
    chat_path.unlink(missing_ok=True)

    args = {"--repl": chat_name}
    inputs = ["__noct__eof__", "my number is 6", "my number + 2?", "exit()"]
    result = runner.invoke(app, cmd_args(**args), input="\n".join(inputs))

    expected_messages = [
        {"role": "system", "content": role.role},
        {"role": "user", "content": "my number is 6"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "my number + 2?"},
        {"role": "assistant", "content": "8"},
    ]
    expected_args = comp_args(role, "", messages=expected_messages)
    completion.assert_called_with(**expected_args)
    assert completion.call_count == 2

    assert result.exit_code == 0
    assert ">>> my number is 6" in result.output
    assert "ok" in result.output
    assert ">>> my number + 2?" in result.output
    assert "8" in result.output


@patch("noct.handlers.handler.completion")
def test_default_repl_stdin(completion):
    completion.side_effect = [mock_comp("ok init"), mock_comp("ok another")]
    chat_name = "_test"
    chat_path = Path(cfg.get("CHAT_CACHE_PATH")) / chat_name
    chat_path.unlink(missing_ok=True)

    my_runner = CliRunner()
    my_app = typer.Typer()
    my_app.command()(main)

    args = {"--repl": chat_name}
    inputs = ["this is stdin", "__noct__eof__", "prompt", "another", "exit()"]
    result = my_runner.invoke(my_app, cmd_args(**args), input="\n".join(inputs))

    expected_messages = [
        {"role": "system", "content": role.role},
        {"role": "user", "content": "this is stdin\n\n\n\nprompt"},
        {"role": "assistant", "content": "ok init"},
        {"role": "user", "content": "another"},
        {"role": "assistant", "content": "ok another"},
    ]
    expected_args = comp_args(role, "", messages=expected_messages)
    completion.assert_called_with(**expected_args)
    assert completion.call_count == 2

    assert result.exit_code == 0
    assert "this is stdin" in result.output
    assert ">>> prompt" in result.output
    assert "ok init" in result.output
    assert ">>> another" in result.output
    assert "ok another" in result.output


@patch("noct.handlers.handler.completion")
def test_repl_dash_temperature_and_top_p(completion):
    completion.return_value = mock_comp("ok")
    chat_name = "_dash"
    inputs = ["--temperature 0.5", "--top-p 0.25", "prompt", "exit()"]
    result = runner.invoke(app, cmd_args(**{"--repl": chat_name}), input="\n".join(inputs))

    assert result.exit_code == 0
    called_kwargs = completion.call_args.kwargs
    assert called_kwargs["temperature"] == 0.5
    assert called_kwargs["top_p"] == 0.25


@patch("noct.command_visualizer.CommandVisualizer.visualize_with_panel")
@patch("noct.handlers.handler.completion")
def test_repl_dash_visualize_toggle(completion, visualize_mock):
    completion.return_value = mock_comp("ls")
    chat_name = "_dash_shell"
    inputs = ["--visualize", "list files", "exit()"]
    result = runner.invoke(
        app, cmd_args(**{"--repl": chat_name, "--shell": True}), input="\n".join(inputs)
    )

    assert result.exit_code == 0
    visualize_mock.assert_called_once()


@patch("noct.handlers.repl_handler.VoiceHandler")
@patch("noct.handlers.repl_handler.check_audio_dependencies", return_value=(True, []))
@patch("noct.handlers.handler.completion")
def test_repl_voice_flag_enables_listen_and_speak(completion, _, voice_handler):
    mock_voice = voice_handler.return_value
    mock_voice.listen.side_effect = ["hello voice", "exit"]
    completion.return_value = mock_comp("ok")
    chat_name = "_dash_voice"
    inputs = ["-v"]
    result = runner.invoke(app, cmd_args(**{"--repl": chat_name}), input="\n".join(inputs))

    assert result.exit_code == 0
    voice_handler.assert_called_once()
    mock_voice.listen.assert_called()
    mock_voice.speak.assert_called()
    completion.assert_called_once()


@patch("noct.handlers.repl_handler.VoiceHandler")
@patch("noct.handlers.repl_handler.check_audio_dependencies", return_value=(True, []))
@patch("noct.handlers.handler.completion")
def test_repl_voice_off_command_returns_to_text(completion, _, voice_handler):
    mock_voice = voice_handler.return_value
    mock_voice.listen.side_effect = ["voice off"]
    chat_name = "_dash_voice_off"
    inputs = ["-v", "exit()"]
    result = runner.invoke(app, cmd_args(**{"--repl": chat_name}), input="\n".join(inputs))

    assert result.exit_code == 0
    voice_handler.assert_called_once()
    mock_voice.listen.assert_called_once()
    completion.assert_not_called()


@patch("noct.handlers.repl_handler.VoiceHandler")
@patch("noct.handlers.repl_handler.check_audio_dependencies", return_value=(True, []))
@patch("noct.handlers.handler.completion")
def test_repl_voice_speaks_even_on_empty_completion(completion, _, voice_handler):
    mock_voice = voice_handler.return_value
    mock_voice.listen.side_effect = ["ask nothing", "exit"]
    completion.return_value = mock_comp("")  # empty completion
    chat_name = "_dash_voice_empty"
    inputs = ["-v"]
    result = runner.invoke(app, cmd_args(**{"--repl": chat_name}), input="\n".join(inputs))

    assert result.exit_code == 0
    mock_voice.speak.assert_called()


@patch("noct.handlers.repl_handler.VoiceHandler")
@patch("noct.handlers.repl_handler.check_audio_dependencies", return_value=(True, []))
@patch("noct.handlers.handler.completion")
def test_repl_voice_retries_on_speak_failure(completion, _, voice_handler):
    voice_one = MagicMock()
    voice_two = MagicMock()
    voice_one.listen.side_effect = ["voice question", "exit"]
    voice_one.speak.side_effect = [RuntimeError("device busy")]
    voice_two.speak.return_value = None
    voice_handler.side_effect = [voice_one, voice_two]
    completion.return_value = mock_comp("ok")
    chat_name = "_voice_retry"
    inputs = ["-v"]
    result = runner.invoke(app, cmd_args(**{"--repl": chat_name}), input="\n".join(inputs))

    assert result.exit_code == 0
    assert voice_one.speak.call_count == 1
    assert voice_two.speak.call_count == 1


@patch("noct.handlers.repl_handler.VoiceHandler")
@patch("noct.handlers.repl_handler.check_audio_dependencies", return_value=(True, []))
@patch("noct.handlers.handler.completion")
def test_repl_voice_warns_when_unavailable(completion, _, voice_handler):
    voice_one = MagicMock()
    voice_one.listen.side_effect = ["bad audio", "exit"]
    voice_one.speak.side_effect = [RuntimeError("device busy")]
    voice_handler.side_effect = [voice_one, Exception("cannot init")]
    completion.return_value = mock_comp("ok")
    chat_name = "_voice_warn"
    inputs = ["-v"]
    result = runner.invoke(app, cmd_args(**{"--repl": chat_name}), input="\n".join(inputs))

    assert result.exit_code == 0
    assert "Voice output unavailable" in result.output


@patch("noct.handlers.repl_handler.VoiceHandler")
@patch("noct.handlers.repl_handler.check_audio_dependencies", return_value=(True, []))
@patch("noct.handlers.handler.completion", side_effect=Exception("boom"))
def test_repl_voice_reads_errors(completion, _, voice_handler):
    mock_voice = voice_handler.return_value
    mock_voice.listen.side_effect = ["cause error", "exit"]
    chat_name = "_dash_voice_error"
    inputs = ["-v"]
    result = runner.invoke(app, cmd_args(**{"--repl": chat_name}), input="\n".join(inputs))

    assert result.exit_code == 0
    mock_voice.speak.assert_called()


@patch("noct.handlers.handler.completion")
def test_llm_options(completion):
    completion.return_value = mock_comp("Berlin")

    args = {
        "prompt": "capital of the Germany?",
        "--model": "gpt-4-test",
        "--temperature": 0.5,
        "--top-p": 0.5,
        "--no-functions": True,
    }
    result = runner.invoke(app, cmd_args(**args))

    expected_args = comp_args(
        role=role,
        prompt=args["prompt"],
        model=args["--model"],
        temperature=args["--temperature"],
        top_p=args["--top-p"],
    )
    completion.assert_called_once_with(**expected_args)
    assert result.exit_code == 0
    assert "Berlin" in result.output


@patch("noct.handlers.handler.completion")
def test_version(completion):
    args = {"--version": True}
    result = runner.invoke(app, cmd_args(**args))

    completion.assert_not_called()
    assert __version__ in result.output


@patch("noct.printer.TextPrinter.live_print")
@patch("noct.printer.MarkdownPrinter.live_print")
@patch("noct.handlers.handler.completion")
def test_markdown(completion, markdown_printer, text_printer):
    completion.return_value = mock_comp("pong")

    args = {"prompt": "ping", "--md": True}
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 0
    markdown_printer.assert_called()
    text_printer.assert_not_called()


@patch("noct.printer.TextPrinter.live_print")
@patch("noct.printer.MarkdownPrinter.live_print")
@patch("noct.handlers.handler.completion")
def test_no_markdown(completion, markdown_printer, text_printer):
    completion.return_value = mock_comp("pong")

    args = {"prompt": "ping", "--no-md": True}
    result = runner.invoke(app, cmd_args(**args))
    assert result.exit_code == 0
    markdown_printer.assert_not_called()
    text_printer.assert_called()
