from abc import ABC, abstractmethod
from typing import Generator

from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown
from typer import secho

from .bunny_animation import BunnyAnimation


class Printer(ABC):
    console = Console()

    @abstractmethod
    def live_print(self, chunks: Generator[str, None, None]) -> str:
        pass

    @abstractmethod
    def static_print(self, text: str) -> str:
        pass

    def __call__(self, chunks: Generator[str, None, None], live: bool = True) -> str:
        if live:
            return self.live_print(chunks)
        with self.console.status("[bold green]Loading..."):
            full_completion = "".join(chunks)
        self.static_print(full_completion)
        return full_completion


class MarkdownPrinter(Printer):
    def __init__(self, theme: str) -> None:
        self.console = Console()
        self.theme = theme

    def live_print(self, chunks: Generator[str, None, None]) -> str:
        full_completion = ""
        # Use stderr for animation when Rich's Live is capturing stdout
        animation = BunnyAnimation(use_stderr=True)
        animation_started = False
        
        try:
            # Start animation before processing chunks
            animation.start()
            animation_started = True
            
            with Live(console=self.console) as live:
                for chunk in chunks:
                    # Stop animation on first chunk
                    if animation_started and chunk:
                        animation.stop()
                        animation_started = False
                    
                    full_completion += chunk
                    markdown = Markdown(markup=full_completion, code_theme=self.theme)
                    live.update(markdown, refresh=True)
        finally:
            # Ensure animation is stopped
            if animation_started:
                animation.stop()
        
        return full_completion

    def static_print(self, text: str) -> str:
        markdown = Markdown(markup=text, code_theme=self.theme)
        self.console.print(markdown)
        return text


class TextPrinter(Printer):
    def __init__(self, color: str) -> None:
        self.color = color

    def live_print(self, chunks: Generator[str, None, None]) -> str:
        full_text = ""
        animation = BunnyAnimation()
        animation_started = False
        
        try:
            # Start animation before processing chunks
            animation.start()
            animation_started = True
            
            for chunk in chunks:
                # Stop animation on first chunk
                if animation_started and chunk:
                    animation.stop()
                    animation_started = False
                
                full_text += chunk
                secho(chunk, fg=self.color, nl=False)
            else:
                print()  # Add new line after last chunk.
        finally:
            # Ensure animation is stopped
            if animation_started:
                animation.stop()
        
        return full_text

    def static_print(self, text: str) -> str:
        secho(text, fg=self.color)
        return text
