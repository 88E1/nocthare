"""Voice control handler for Nocthare."""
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
    """Handles voice input and output for Nocthare."""

    def __init__(self):
        self.recognizer = None
        self.microphone = None
        self.tts_engine = None
        self._init_speech_recognition()
        self._init_local_tts()

    def _init_speech_recognition(self) -> None:
        """Initialize speech recognition."""
        try:
            import speech_recognition as sr

            self.recognizer = sr.Recognizer()
            self.microphone = sr.Microphone()

            # Adjust for ambient noise
            with self.microphone as source:
                console.print("[yellow]Adjusting for ambient noise... Please wait.[/yellow]")
                self.recognizer.adjust_for_ambient_noise(source, duration=1)
            console.print("[green]✓ Microphone ready![/green]")
        except Exception as e:
            console.print(f"[yellow]Local microphone initialization failed: {e}[/yellow]")
            console.print("[yellow]Will use OpenAI Whisper API for transcription...[/yellow]")
            self.recognizer = None
            self.microphone = None

    def _ensure_local_tts(self) -> None:
        """Make sure the local TTS engine is ready for fallback."""
        if self.tts_engine:
            return
        self._init_local_tts()

    def _init_local_tts(self) -> None:
        """Initialize local TTS engine."""
        try:
            import pyttsx3

            self.tts_engine = pyttsx3.init()
            # Configure voice properties
            voices = self.tts_engine.getProperty("voices")
            if voices:
                # Try to use a more natural voice
                self.tts_engine.setProperty("voice", voices[0].id)
            self.tts_engine.setProperty("rate", 150)  # Speed
            self.tts_engine.setProperty("volume", 0.9)  # Volume
        except Exception as e:
            console.print(f"[yellow]Local TTS not available: {e}[/yellow]")
            self.tts_engine = None

    def _get_animated_panel(self, frame: int) -> Panel:
        """Generate animated panel with blinking mouth and loading dots."""
        # Cycle through two face expressions: o.o, ^o^
        faces = ["o.o", "^o^"]
        face_raw = faces[frame % 2]
        dots = "." * ((frame % 3) + 1)
        
        # Colorize the face: make eyes bright red, keep mouth white
        if face_raw == "o.o":
            # o.o -> o (red), . (white), o (red)
            face = f"[bright_red]o[/bright_red].[bright_red]o[/bright_red]"
        else:  # ^o^
            # ^o^ -> ^ (red), o (white), ^ (red)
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
        """
        Listen for voice input and convert to text.

        Args:
            timeout: Seconds to wait for speech to start
            phrase_time_limit: Maximum seconds for a phrase

        Returns:
            Transcribed text or None if error
        """
        # Animated display - try Live, fall back to static display if conflict
        animation_running = threading.Event()
        animation_running.set()
        current_frame = [0]
        animation_started = [False]
        
        def animate():
            """Animation thread that updates the display."""
            try:
                # Try to use Live for smooth animation
                try:
                    with Live(self._get_animated_panel(0), console=console, refresh_per_second=2) as live:
                        animation_started[0] = True
                        while animation_running.is_set():
                            current_frame[0] += 1
                            live.update(self._get_animated_panel(current_frame[0]))
                            time.sleep(0.5)
                except Exception:
                    # Live failed (probably conflict with another Live display)
                    # Fall back to static display - show panel once without animation
                    if not animation_started[0]:
                        console.print(self._get_animated_panel(0))
                        animation_started[0] = True
                    # Just wait while listening - don't print anything else
                    while animation_running.is_set():
                        time.sleep(0.1)  # Check more frequently
            except Exception:
                # If animation fails completely, show static panel only once
                if not animation_started[0]:
                    console.print(self._get_animated_panel(0))
                    animation_started[0] = True
        
        # Start animation thread
        anim_thread = threading.Thread(target=animate, daemon=True)
        anim_thread.start()
        
        try:
            # Try local recognition first
            if self.recognizer and self.microphone:
                try:
                    with self.microphone as source:
                        audio = self.recognizer.listen(
                            source, timeout=timeout, phrase_time_limit=phrase_time_limit
                        )

                    # Try Google Speech Recognition (free, requires internet)
                    try:
                        import speech_recognition as sr

                        text = self.recognizer.recognize_google(audio)
                        animation_running.clear()
                        console.print(f"[green]✓ Heard:[/green] [bold]{text}[/bold]")
                        return text
                    except sr.UnknownValueError:
                        animation_running.clear()
                        time.sleep(0.3)  # Give animation thread time to stop
                        console.print()  # Newline to separate from animation
                        console.print("[red]Could not understand audio[/red]")
                        return None
                    except sr.RequestError as e:
                        animation_running.clear()
                        time.sleep(0.3)  # Give animation thread time to stop
                        console.print()  # Newline to separate from animation
                        console.print(f"[yellow]Google API error. Please try again.[/yellow]")
                        return None
                except Exception as e:
                    animation_running.clear()
                    time.sleep(0.3)  # Give animation thread time to stop
                    console.print()  # Newline to separate from animation
                    console.print(f"[yellow]Local recognition failed: {e}[/yellow]")
                    return None

            # No microphone available
            animation_running.clear()
            time.sleep(0.3)  # Give animation thread time to stop
            console.print()  # Newline to separate from animation
            console.print("[yellow]Could not transcribe audio. Please try again.[/yellow]")
            return None
        finally:
            animation_running.clear()
            time.sleep(0.3)  # Give animation thread time to stop

    def speak(self, text: str, show_text: bool = True) -> None:
        """
        Convert text to speech and play it.

        Args:
            text: Text to speak
            show_text: Whether to display text while speaking
        """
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
            # Fallback: just print
            console.print(f"[yellow]TTS not available. Text: {text}[/yellow]")

    def _speak_local(self, text: str) -> None:
        """Use local TTS engine."""
        if self.tts_engine:
            try:
                self.tts_engine.say(text)
                self.tts_engine.runAndWait()
            except Exception as e:
                console.print(f"[red]Local TTS error: {e}[/red]")
                # Force reinitialization next time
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
        """
        Enter interactive voice mode.

        Args:
            handler_callback: Function to handle the prompt (from DefaultHandler)
            model: LLM model to use
            temperature: Temperature setting
            top_p: Top-p setting
            caching: Whether to cache
            functions: Optional function schemas
            is_shell_mode: Whether we're in shell command mode
        """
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
                # Listen for command
                user_input = self.listen(timeout=timeout, phrase_time_limit=phrase_limit)

                if not user_input:
                    console.print("[yellow]No input detected. Try again.[/yellow]")
                    continue

                # Handle special commands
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

                # Process the command
                console.print(f"\n[bold]Processing:[/bold] {user_input}\n")

                # Get response from handler
                response = handler_callback(
                    prompt=user_input,
                    model=model,
                    temperature=temperature,
                    top_p=top_p,
                    caching=caching,
                    functions=functions,
                )

                last_response = response

                # Speak the response
                self.speak(response, show_text=True)

                # For shell commands, ask for confirmation
                if is_shell_mode:
                    console.print(
                        "\n[yellow]Execute this command? Say 'yes' or 'no'[/yellow]"
                    )
                    confirmation = self.listen(timeout=3, phrase_time_limit=5)

                    if confirmation and "yes" in confirmation.lower():
                        # Import here to avoid circular dependency
                        from ..utils import run_command

                        console.print("[green]Executing command...[/green]")
                        run_command(response)
                    else:
                        console.print("[yellow]Command cancelled.[/yellow]")

            except KeyboardInterrupt:
                console.print("\n[yellow]Voice mode interrupted.[/yellow]")
                break
            except Exception as e:
                error_msg = str(e)
                # Use a shortened error message for speech
                user_friendly_msg = f"Error: {error_msg[:100]}"
                if len(error_msg) > 100:
                    user_friendly_msg += "..."

                console.print(f"[red]Error: {error_msg}[/red]")
                # Speak a user-friendly message instead of full traceback
                self.speak(user_friendly_msg, show_text=False)

