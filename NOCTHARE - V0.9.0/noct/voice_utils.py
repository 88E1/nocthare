import platform
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from rich.console import Console

console = Console()


def check_audio_dependencies() -> Tuple[bool, list[str]]:
    missing = []

    try:
        import pyaudio
    except ImportError:
        missing.append("pyaudio")

    try:
        import speech_recognition
    except ImportError:
        missing.append("SpeechRecognition")

    try:
        import pyttsx3
    except ImportError:
        missing.append("pyttsx3")

    system = platform.system()
    if system == "Darwin":
        if not Path("/usr/bin/afplay").exists():
            pass
    elif system == "Linux":
        try:
            subprocess.run(
                ["which", "mpg123"], check=True, capture_output=True, timeout=2
            )
        except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
            try:
                subprocess.run(
                    ["which", "aplay"], check=True, capture_output=True, timeout=2
                )
            except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
                pass

    all_dependencies_available = len(missing) == 0
    return all_dependencies_available, missing


def check_microphone_availability() -> Tuple[bool, Optional[str]]:
    try:
        import speech_recognition as sr

        try:
            mic = sr.Microphone()
            mic_list = sr.Microphone.list_microphone_names()
            if not mic_list:
                return False, "No microphones detected on this system."
            return True, None
        except OSError as os_error:
            return False, f"Microphone access error: {str(os_error)}"
        except Exception as unexpected_error:
            return False, f"Unexpected error checking microphone: {str(unexpected_error)}"
    except ImportError:
        return False, "SpeechRecognition not installed. Install with: pip install nocthare[voice]"


def install_voice_dependencies_instructions() -> None:
    console.print("[bold yellow]Voice mode requires additional dependencies:[/bold yellow]")
    console.print("\n[bold]Install with:[/bold]")
    console.print("  pip install nocthare[voice]")
    console.print("\n[bold]Note:[/bold] pyaudio may require system dependencies:")

    system = platform.system()
    if system == "Darwin":
        console.print("  brew install portaudio")
    elif system == "Linux":
        console.print("  sudo apt-get install portaudio19-dev python3-pyaudio")
        console.print("  # Or on other distributions:")
        console.print("  # sudo yum install portaudio-devel")
        console.print("  # sudo pacman -S portaudio")
    elif system == "Windows":
        console.print("  pip install pipwin")
        console.print("  pipwin install pyaudio")
    else:
        console.print("  Please install portaudio for your system")
