"""Voice utility functions for dependency checking and audio operations."""
import platform
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from rich.console import Console

console = Console()


def check_audio_dependencies() -> Tuple[bool, list[str]]:
    """
    Check if required audio dependencies are available.

    Returns:
        Tuple of (all_available, missing_dependencies)
    """
    missing = []

    # Check pyaudio
    try:
        import pyaudio  # noqa: F401
    except ImportError:
        missing.append("pyaudio")

    # Check speech_recognition
    try:
        import speech_recognition  # noqa: F401
    except ImportError:
        missing.append("SpeechRecognition")

    # Check TTS
    try:
        import pyttsx3  # noqa: F401
    except ImportError:
        missing.append("pyttsx3")

    # Check OS-specific audio players
    system = platform.system()
    if system == "Darwin":  # macOS
        if not Path("/usr/bin/afplay").exists():
            # afplay should always exist on macOS, but check anyway
            pass  # Not adding to missing as it's built-in
    elif system == "Linux":
        # Check for mpg123 or aplay
        try:
            subprocess.run(
                ["which", "mpg123"], check=True, capture_output=True, timeout=2
            )
        except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
            # Try aplay as fallback
            try:
                subprocess.run(
                    ["which", "aplay"], check=True, capture_output=True, timeout=2
                )
            except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
                # Audio player not critical, just warn
                pass

    return len(missing) == 0, missing


def check_microphone_availability() -> Tuple[bool, Optional[str]]:
    """
    Detect if microphone is accessible.

    Returns:
        Tuple of (is_available, error_message)
    """
    try:
        import speech_recognition as sr

        try:
            mic = sr.Microphone()
            # Try to list microphones (this will fail if no mic access)
            mic_list = sr.Microphone.list_microphone_names()
            if not mic_list:
                return False, "No microphones detected on this system."
            return True, None
        except OSError as e:
            return False, f"Microphone access error: {str(e)}"
        except Exception as e:
            return False, f"Unexpected error checking microphone: {str(e)}"
    except ImportError:
        return False, "SpeechRecognition not installed. Install with: pip install nocthare[voice]"
def install_voice_dependencies_instructions() -> None:
    """Print instructions for installing voice dependencies."""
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

