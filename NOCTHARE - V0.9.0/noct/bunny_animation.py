import os
import random
import sys
import threading
import time
from typing import Any, Optional


class BunnyEarsAnimation:
    def __init__(self, message: str = "Generating fix", color: str = "cyan") -> None:
        self.bunny_ears = "Ი︵𐑼"
        self.message = message
        self.dots = [".", "..", "..."]
        self.dot_index = 0
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.output_stream = sys.stdout

        self.colors = {
            "cyan": "\033[36m",
            "green": "\033[32m",
            "yellow": "\033[33m",
            "red": "\033[31m",
            "magenta": "\033[35m",
            "white": "\033[37m",
        }
        self.color_code = self.colors.get(color, self.colors["cyan"])
        self.reset_color = "\033[0m"
        self.use_ansi = self._test_ansi_support()

    def _test_ansi_support(self) -> bool:
        if os.getenv("TERM") == "dumb" or not self.output_stream.isatty():
            return False

        if sys.platform == "win32":
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.GetStdHandle(-11)
                mode = ctypes.c_ulong()
                kernel32.GetConsoleMode(handle, ctypes.byref(mode))
                mode.value |= 0x0004
                kernel32.SetConsoleMode(handle, mode)
            except Exception:
                pass
        return True

    def _animate(self) -> None:
        while self.running:
            dots = self.dots[self.dot_index]

            if self.use_ansi:
                display = f"\r{self.color_code}{self.bunny_ears}{self.reset_color} {self.message}{dots}   "
            else:
                display = f"\r{self.bunny_ears} {self.message}{dots}   "

            self.output_stream.write(display)
            self.output_stream.flush()

            self.dot_index = (self.dot_index + 1) % len(self.dots)
            time.sleep(0.4)

    def start(self) -> None:
        if self.running:
            return

        self.running = True
        self.dot_index = 0

        if self.use_ansi:
            display = f"{self.color_code}{self.bunny_ears}{self.reset_color} {self.message}.   "
        else:
            display = f"{self.bunny_ears} {self.message}.   "

        self.output_stream.write(display)
        self.output_stream.flush()

        self.thread = threading.Thread(target=self._animate, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        if not self.running:
            return

        self.running = False

        if self.thread:
            self.thread.join(timeout=0.5)

        if self.use_ansi:
            self.output_stream.write("\r\033[K")
        else:
            self.output_stream.write("\r" + " " * 50 + "\r")

        self.output_stream.flush()

    def __enter__(self) -> "BunnyEarsAnimation":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        self.stop()
        return False


class BunnyAnimation:
    def __init__(self, use_stderr: bool = False) -> None:
        self.eye_expressions = [
            " -.-",
            " ^_^",
            " o_o",
            " ~_~",
            " -_-",
            " >_<",
            " *_*",
            " T_T",
            " ^o^",
            " @_@",
        ]
        self.loading_dots = [".", "..", "..."]
        self.loading_index = 0
        self.top_line = " (\\__/)"
        self.bottom_line = " o_(\")(\")"
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.frame_index = 0
        self.lines_printed = 0
        self.start_time: float = 0.0
        self.output_stream = sys.stderr if use_stderr else sys.stdout
        self.use_ansi = self._test_ansi_support()
        self.is_golden = random.randint(1, 1000) == 1
        self.golden_color = "\033[93m"
        self.red_color = "\033[1;31m"
        self.reset_color = "\033[0m"

    def _test_ansi_support(self) -> bool:
        if os.getenv("TERM") == "dumb" or not self.output_stream.isatty():
            return False

        if sys.platform == "win32":
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.GetStdHandle(-11 if self.output_stream == sys.stdout else -12)
                mode = ctypes.c_ulong()
                kernel32.GetConsoleMode(handle, ctypes.byref(mode))
                mode.value |= 0x0004
                kernel32.SetConsoleMode(handle, mode)
            except Exception:
                pass

        return True

    def _colorize_eyes_only(self, expression: str) -> str:
        if not self.use_ansi:
            return expression

        if self.is_golden:
            color_start = self.golden_color
        else:
            color_start = self.red_color
        color_end = self.reset_color

        if len(expression) >= 4:
            result = (
                expression[0]
                + color_start + expression[1] + color_end
                + expression[2]
                + color_start + expression[3] + color_end
            )
            if len(expression) > 4:
                result += expression[4:]
            return result
        return expression

    def _format_timer(self) -> str:
        elapsed = time.time() - self.start_time
        if elapsed < 60:
            return f" {elapsed:.1f} seconds"
        mins = int(elapsed // 60)
        secs = elapsed % 60
        return f" {mins} min {secs:.1f} seconds"

    def _animate(self) -> None:
        ANIMATION_LINES = 4
        ansi_failed = False

        while self.running:
            if not self.use_ansi or ansi_failed:
                time.sleep(0.1)
                continue

            try:
                self.output_stream.write(f"\033[{ANIMATION_LINES}A")
                self.output_stream.flush()

                for i in range(ANIMATION_LINES):
                    self.output_stream.write("\033[K")
                    if i < ANIMATION_LINES - 1:
                        self.output_stream.write("\033[1B")

                self.output_stream.write(f"\033[3A")
                self.output_stream.flush()
            except Exception:
                ansi_failed = True
                self.use_ansi = False
                continue

            self.lines_printed = ANIMATION_LINES

            colored_expression = self._colorize_eyes_only(self.eye_expressions[self.frame_index])
            loading_dots = self.loading_dots[self.loading_index]

            self.output_stream.write(self.top_line)
            self.output_stream.write(f" {loading_dots}")
            self.output_stream.write("\n")
            self.output_stream.write(f" ({colored_expression})")
            self.output_stream.write("\n")
            self.output_stream.write(self.bottom_line)
            self.output_stream.write("\n")
            timer_str = self._format_timer()
            self.output_stream.write(f"{timer_str}")
            self.output_stream.write("\n")
            self.output_stream.flush()

            self.frame_index = (self.frame_index + 1) % len(self.eye_expressions)
            self.loading_index = (self.loading_index + 1) % len(self.loading_dots)
            time.sleep(0.3)

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.frame_index = 0
        self.lines_printed = 0
        self.start_time = time.time()

        if not self.use_ansi:
            self.output_stream.write("Loading...\n")
            self.output_stream.flush()
            self.lines_printed = 1
            return

        self.lines_printed = 4

        colored_expression = self._colorize_eyes_only(self.eye_expressions[0])
        loading_dots = self.loading_dots[0]

        self.output_stream.write(self.top_line)
        self.output_stream.write(f" {loading_dots}")
        self.output_stream.write("\n")
        self.output_stream.write(f" ({colored_expression})")
        self.output_stream.write("\n")
        self.output_stream.write(self.bottom_line)
        self.output_stream.write("\n")
        self.output_stream.write(" 0.0 seconds\n")
        self.output_stream.flush()

        self.thread = threading.Thread(target=self._animate, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        if not self.running:
            return

        self.running = False

        if self.thread:
            self.thread.join(timeout=0.5)

        time.sleep(0.1)

        if self.use_ansi and self.lines_printed > 0:
            try:
                if self.lines_printed == 4:
                    self.output_stream.write("\033[4A")
                    for i in range(4):
                        self.output_stream.write("\033[K")
                        if i < 3:
                            self.output_stream.write("\033[1B")
                    self.output_stream.write("\033[2A")
                    self.output_stream.write("\n")
                    self.output_stream.write("\r")
                elif self.lines_printed == 1:
                    self.output_stream.write("\033[1A")
                    self.output_stream.write("\033[K")
                    self.output_stream.write("\r")
            except Exception:
                pass

        self.output_stream.flush()
        self.lines_printed = 0
