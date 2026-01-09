import threading
import time
from typing import Callable, Optional

import typer
from rich.console import Console
from rich.live import Live
from rich.panel import Panel

from .config import cfg

console = Console()


class VoiceHandler:
    def __init__(self):
        self.recognizer = None
        self.microphone = None
        self.tts_engine = None
        self._init_speech_recognition()
        self._init_local_tts()

    def _init_speech_recognition(self) -> None:
        try:
            import speech_recognition as sr

            self.recognizer = sr.Recognizer()
            self.microphone = sr.Microphone()

            with self.microphone as source:
                console.print("[yellow]Adjusting for ambient noise... Please wait.[/yellow]")
                self.recognizer.adjust_for_ambient_noise(source, duration=1)
            console.print("[green]✓ Microphone ready![/green]")
        except Exception as initialization_error:
            console.print(f"[yellow]Local microphone initialization failed: {initialization_error}[/yellow]")
            console.print("[yellow]Will use OpenAI Whisper API for transcription...[/yellow]")
            self.recognizer = None
            self.microphone = None

    def _ensure_local_tts(self) -> None:
        if self.tts_engine:
            return
        self._init_local_tts()

    def _init_local_tts(self) -> None:
        try:
            import pyttsx3

            self.tts_engine = pyttsx3.init()
            voices = self.tts_engine.getProperty("voices")
            if voices:
                self.tts_engine.setProperty("voice", voices[0].id)
            self.tts_engine.setProperty("rate", 150)
            self.tts_engine.setProperty("volume", 0.9)
        except Exception as tts_initialization_error:
            console.print(f"[yellow]Local TTS not available: {tts_initialization_error}[/yellow]")
            self.tts_engine = None

    def _get_animated_panel(self, frame: int) -> Panel:
        faces = ["o.o", "^o^"]
        face_raw = faces[frame % 2]
        dots = "." * ((frame % 3) + 1)

        if face_raw == "o.o":
            face = f"[bright_red]o[/bright_red].[bright_red]o[/bright_red]"
        else:
            face = f"[bright_red]^[/bright_red]o[bright_red]^[/bright_red]"

        return Panel(
            f"[white]  (\\__/)\n"
            f"  ( {face}) 🎤[white]{dots}[/white]\n"
            f"  o_(\")(\")\n[/white]"
            f"\n"
            f"[dim]Speak your command now![/dim]",
            border_style="white",
        )

    def listen(
        self, timeout: int = 5, phrase_time_limit: int = 10
    ) -> Optional[str]:
        animation_running = threading.Event()
        animation_running.set()
        current_frame = [0]
        animation_started = [False]

        def animate():
            try:
                try:
                    with Live(self._get_animated_panel(0), console=console, refresh_per_second=2) as live:
                        animation_started[0] = True
                        while animation_running.is_set():
                            current_frame[0] += 1
                            live.update(self._get_animated_panel(current_frame[0]))
                            time.sleep(0.5)
                except Exception:
                    if not animation_started[0]:
                        console.print(self._get_animated_panel(0))
                        animation_started[0] = True
                    while animation_running.is_set():
                        time.sleep(0.1)
            except Exception:
                if not animation_started[0]:
                    console.print(self._get_animated_panel(0))
                    animation_started[0] = True

        animation_thread = threading.Thread(target=animate, daemon=True)
        animation_thread.start()

        try:
            if self.recognizer and self.microphone:
                try:
                    with self.microphone as source:
                        audio = self.recognizer.listen(
                            source, timeout=timeout, phrase_time_limit=phrase_time_limit
                        )

                    try:
                        import speech_recognition as sr

                        text = self.recognizer.recognize_google(audio)
                        animation_running.clear()
                        console.print(f"[green]✓ Heard:[/green] [bold]{text}[/bold]")
                        return text
                    except sr.UnknownValueError:
                        animation_running.clear()
                        time.sleep(0.3)
                        console.print()
                        console.print("[red]Could not understand audio[/red]")
                        return None
                    except sr.RequestError:
                        animation_running.clear()
                        time.sleep(0.3)
                        console.print()
                        console.print(f"[yellow]Google API error. Please try again.[/yellow]")
                        return None
                except Exception as recognition_error:
                    animation_running.clear()
                    time.sleep(0.3)
                    console.print()
                    console.print(f"[yellow]Local recognition failed: {recognition_error}[/yellow]")
                    return None

            animation_running.clear()
            time.sleep(0.3)
            console.print()
            console.print("[yellow]Could not transcribe audio. Please try again.[/yellow]")
            return None
        finally:
            animation_running.clear()
            time.sleep(0.3)

    def speak(self, text: str, show_text: bool = True) -> None:
        if show_text:
            console.print(
                Panel(
                    f"[bold white]🔊 Speaking:[/bold white]\n[dim]{text}[/dim]",
                    border_style="white",
                )
            )

        self._ensure_local_tts()
        if self.tts_engine:
            self._speak_local(text)
        else:
            console.print(f"[yellow]TTS not available. Text: {text}[/yellow]")

    def _speak_local(self, text: str) -> None:
        if self.tts_engine:
            try:
                self.tts_engine.say(text)
                self.tts_engine.runAndWait()
            except Exception as tts_error:
                console.print(f"[red]Local TTS error: {tts_error}[/red]")
                self.tts_engine = None
        else:
            console.print(f"[yellow]Local TTS not available. Text: {text}[/yellow]")

    def voice_interactive_mode(
        self,
        handler_callback: Callable[..., str],
        model: str,
        temperature: float,
        top_p: float,
        caching: bool,
        functions: Optional[list] = None,
        is_shell_mode: bool = False,
    ) -> None:
        console.print(
            Panel(
                "[bold white]🎙️ Voice Mode Activated[/bold white]\n\n"
                "[dim]Say 'exit' or 'quit' to stop[/dim]\n"
                "[dim]Say 'repeat' to hear the last response again[/dim]",
                border_style="white",
            )
        )

        last_response = None
        timeout = int(cfg.get("VOICE_TIMEOUT"))
        phrase_limit = int(cfg.get("VOICE_PHRASE_LIMIT"))

        while True:
            try:
                user_input = self.listen(timeout=timeout, phrase_time_limit=phrase_limit)

                if not user_input:
                    console.print("[yellow]No input detected. Try again.[/yellow]")
                    continue

                user_input_lower = user_input.lower().strip()
                if user_input_lower in ["exit", "quit", "stop"]:
                    self.speak("Goodbye!", show_text=False)
                    break

                if user_input_lower == "repeat":
                    if last_response:
                        self.speak(last_response, show_text=True)
                    else:
                        self.speak("No previous response to repeat.")
                    continue

                if user_input_lower == "cancel":
                    console.print("[yellow]Operation cancelled.[/yellow]")
                    continue

                console.print(f"\n[bold]Processing:[/bold] {user_input}\n")

                response = handler_callback(
                    prompt=user_input,
                    model=model,
                    temperature=temperature,
                    top_p=top_p,
                    caching=caching,
                    functions=functions,
                )

                last_response = response

                self.speak(response, show_text=True)

                if is_shell_mode:
                    console.print(
                        "\n[yellow]Execute this command? Say 'yes' or 'no'[/yellow]"
                    )
                    confirmation = self.listen(timeout=3, phrase_time_limit=5)

                    if confirmation and "yes" in confirmation.lower():
                        from ..utils import run_command

                        console.print("[green]Executing command...[/green]")
                        run_command(response)
                    else:
                        console.print("[yellow]Command cancelled.[/yellow]")

            except KeyboardInterrupt:
                console.print("\n[yellow]Voice mode interrupted.[/yellow]")
                break
            except Exception as voice_error:
                error_message = str(voice_error)
                MAX_ERROR_MESSAGE_LENGTH = 100
                user_friendly_message = f"Error: {error_message[:MAX_ERROR_MESSAGE_LENGTH]}"
                if len(error_message) > MAX_ERROR_MESSAGE_LENGTH:
                    user_friendly_message += "..."

                console.print(f"[red]Error: {error_message}[/red]")
                self.speak(user_friendly_message, show_text=False)
