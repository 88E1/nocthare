"""ASCII bunny hopping animation for thinking indicator."""
import os
import random
import sys
import threading
import time
from typing import Optional


class BunnyEarsAnimation:
    """Simple bunny ears animation with dots for loading states."""
    
    def __init__(self, message: str = "Generating fix", color: str = "cyan"):
        self.bunny_ears = "Ი︵𐑼"
        self.message = message
        self.dots = [".", "..", "..."]
        self.dot_index = 0
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.output_stream = sys.stdout
        
        # ANSI color codes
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
        """Test if ANSI codes work on this terminal."""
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
    
    def _animate(self):
        """Animation loop running in background thread."""
        while self.running:
            # Build the display string
            dots = self.dots[self.dot_index]
            
            if self.use_ansi:
                display = f"\r{self.color_code}{self.bunny_ears}{self.reset_color} {self.message}{dots}   "
            else:
                display = f"\r{self.bunny_ears} {self.message}{dots}   "
            
            self.output_stream.write(display)
            self.output_stream.flush()
            
            # Cycle dots
            self.dot_index = (self.dot_index + 1) % len(self.dots)
            time.sleep(0.4)
    
    def start(self):
        """Start the animation."""
        if self.running:
            return
        
        self.running = True
        self.dot_index = 0
        
        # Initial display
        if self.use_ansi:
            display = f"{self.color_code}{self.bunny_ears}{self.reset_color} {self.message}.   "
        else:
            display = f"{self.bunny_ears} {self.message}.   "
        
        self.output_stream.write(display)
        self.output_stream.flush()
        
        # Start animation thread
        self.thread = threading.Thread(target=self._animate, daemon=True)
        self.thread.start()
    
    def stop(self):
        """Stop the animation and clear the line."""
        if not self.running:
            return
        
        self.running = False
        
        if self.thread:
            self.thread.join(timeout=0.5)
        
        # Clear the line
        if self.use_ansi:
            self.output_stream.write("\r\033[K")  # Return to start and clear line
        else:
            # Fallback: overwrite with spaces
            self.output_stream.write("\r" + " " * 50 + "\r")
        
        self.output_stream.flush()
    
    def __enter__(self):
        """Context manager entry."""
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.stop()
        return False


class BunnyAnimation:
    """Displays a bunny hopping animation in grass."""
    
    def __init__(self, use_stderr: bool = False):
        # Only the eye expressions change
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
        # Loading dots sequence
        self.loading_dots = [".", "..", "..."]
        self.loading_index = 0
        # Static bunny parts
        self.top_line = " (\\__/)"
        self.bottom_line = " o_(\")(\")"
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.frame_index = 0
        self.lines_printed = 0
        self.start_time: float = 0.0  # Track when animation started for timer
        # Use stderr when Rich's Live might be capturing stdout
        self.output_stream = sys.stderr if use_stderr else sys.stdout
        # Check if ANSI codes are supported (Windows 10+ supports them)
        # But also test if they actually work
        self.use_ansi = self._test_ansi_support()
        # 1 in  chance for golden yellow bunny
        self.is_golden = random.randint(1, 1000) == 1
        # ANSI color codes
        self.golden_color = "\033[93m"  # Bright yellow (golden)
        self.red_color = "\033[1;31m"  # Bold red (same as eyes in main ASCII art)
        self.reset_color = "\033[0m"  # Reset to default
    
    def _test_ansi_support(self) -> bool:
        """Test if ANSI codes actually work on this terminal."""
        if os.getenv("TERM") == "dumb" or not self.output_stream.isatty():
            return False
        
        # On Windows, try to enable ANSI if possible
        if sys.platform == "win32":
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                # Enable ANSI escape sequences (ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004)
                # Get handle for stdout (-11) or stderr (-12)
                handle = kernel32.GetStdHandle(-11 if self.output_stream == sys.stdout else -12)
                mode = ctypes.c_ulong()
                kernel32.GetConsoleMode(handle, ctypes.byref(mode))
                mode.value |= 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
                kernel32.SetConsoleMode(handle, mode)
            except Exception:
                pass
        
        # Basic check - if we're on Windows and it's a TTY, assume it works
        # The actual test would require interactive testing which is complex
        return True
    
    def _colorize_eyes_only(self, expression: str) -> str:
        """Color only the eyes in the expression, leaving the mouth white."""
        if not self.use_ansi:
            return expression
        
        # Determine color to use
        if self.is_golden:
            color_start = self.golden_color
        else:
            color_start = self.red_color
        color_end = self.reset_color
        
        # Most expressions follow pattern: [space][eye1][mouth][eye2]
        # Color only positions 1 and 3 (the eyes)
        if len(expression) >= 4:
            result = (
                expression[0]  # space
                + color_start + expression[1] + color_end  # eye1
                + expression[2]  # mouth (stays white)
                + color_start + expression[3] + color_end  # eye2
            )
            # Handle any remaining characters (shouldn't be any, but just in case)
            if len(expression) > 4:
                result += expression[4:]
            return result
        else:
            # Fallback: if expression doesn't match expected pattern, return as-is
            return expression
        
    def _format_timer(self) -> str:
        """Format elapsed time as a timer string."""
        elapsed = time.time() - self.start_time
        if elapsed < 60:
            return f" {elapsed:.1f} seconds"
        else:
            mins = int(elapsed // 60)
            secs = elapsed % 60
            return f" {mins} min {secs:.1f} seconds"
    
    def _animate(self):
        """Internal animation loop."""
        # Animation always prints exactly 4 lines (bunny + timer)
        ANIMATION_LINES = 4
        
        # Track if we've detected ANSI failure
        ansi_failed = False
        
        while self.running:
            if not self.use_ansi or ansi_failed:
                # If ANSI doesn't work, don't animate to avoid stacking
                # Just wait until stopped
                time.sleep(0.1)
                continue
            
            try:
                # Clear previous frame by moving cursor up exactly 4 lines
                # (to where the animation started)
                self.output_stream.write(f"\033[{ANIMATION_LINES}A")
                self.output_stream.flush()
                
                # Clear each of the 4 lines
                for i in range(ANIMATION_LINES):
                    self.output_stream.write("\033[K")  # Clear line
                    if i < ANIMATION_LINES - 1:
                        self.output_stream.write("\033[1B")  # Move down
                
                # After clearing all 4 lines, we're at the 4th line
                # Move back up 3 lines to the 1st line to redraw
                self.output_stream.write(f"\033[3A")
                self.output_stream.flush()
            except Exception:
                # If ANSI codes fail, disable animation to prevent stacking
                ansi_failed = True
                self.use_ansi = False
                continue
            
            # Draw bunny with current eye expression
            self.lines_printed = ANIMATION_LINES  # Track for stop() method
            
            # Color only the eyes, leaving mouth white
            colored_expression = self._colorize_eyes_only(self.eye_expressions[self.frame_index])
            
            # Get current loading dots
            loading_dots = self.loading_dots[self.loading_index]
            
            self.output_stream.write(self.top_line)
            self.output_stream.write(f" {loading_dots}")
            self.output_stream.write("\n")
            self.output_stream.write(f" ({colored_expression})")
            self.output_stream.write("\n")
            self.output_stream.write(self.bottom_line)
            self.output_stream.write("\n")
            # Timer line
            timer_str = self._format_timer()
            self.output_stream.write(f"{timer_str}")
            self.output_stream.write("\n")
            self.output_stream.flush()
            
            # Cycle through eye expressions
            self.frame_index = (self.frame_index + 1) % len(self.eye_expressions)
            # Cycle through loading dots
            self.loading_index = (self.loading_index + 1) % len(self.loading_dots)
            time.sleep(0.3)
    
    def start(self):
        """Start the animation."""
        if self.running:
            return
        self.running = True
        self.frame_index = 0
        self.lines_printed = 0
        self.start_time = time.time()  # Start the timer
        
        # If ANSI doesn't work, show a simple one-line indicator to avoid stacking
        if not self.use_ansi:
            # Just show a simple loading message once
            self.output_stream.write("Loading...\n")
            self.output_stream.flush()
            self.lines_printed = 1
            # Don't start animation thread for non-ANSI terminals
            return
        
        # Print initial frame
        self.lines_printed = 4  # Top, eyes, bottom, timer
        
        # Color only the eyes, leaving mouth white
        colored_expression = self._colorize_eyes_only(self.eye_expressions[0])
        
        # Get initial loading dots
        loading_dots = self.loading_dots[0]
        
        self.output_stream.write(self.top_line)
        self.output_stream.write(f" {loading_dots}")
        self.output_stream.write("\n")
        self.output_stream.write(f" ({colored_expression})")
        self.output_stream.write("\n")
        self.output_stream.write(self.bottom_line)
        self.output_stream.write("\n")
        # Timer line (initial)
        self.output_stream.write(" 0.0 seconds\n")
        self.output_stream.flush()
        # Start animation thread
        self.thread = threading.Thread(target=self._animate, daemon=True)
        self.thread.start()
    
    def stop(self):
        """Stop the animation."""
        if not self.running:
            return
        
        # Set running to False first to stop the animation loop
        self.running = False
        
        # Wait for thread to finish
        if self.thread:
            self.thread.join(timeout=0.5)
        
        # Small delay to ensure thread has fully stopped
        time.sleep(0.1)
        
        # Clear the animation if ANSI works and we know how many lines we printed
        if self.use_ansi and self.lines_printed > 0:
            try:
                # Move cursor up to clear the animation
                if self.lines_printed == 4:
                    # Clear the 4-line bunny animation (bunny + timer)
                    self.output_stream.write("\033[4A")  # Move up 4 lines
                    for i in range(4):
                        self.output_stream.write("\033[K")  # Clear line
                        if i < 3:
                            self.output_stream.write("\033[1B")  # Move down
                    # Move up 2 lines, then add newline for space above
                    # Results in 1 line below the response
                    self.output_stream.write("\033[2A")
                    self.output_stream.write("\n")  # 1 line space above
                    self.output_stream.write("\r")  # Return to start of line
                elif self.lines_printed == 1:
                    # Clear the simple "Loading..." message
                    self.output_stream.write("\033[1A")  # Move up 1 line
                    self.output_stream.write("\033[K")  # Clear line
                    self.output_stream.write("\r")  # Return to start
            except Exception:
                # If clearing fails, just continue - animation will be overwritten
                pass
        
        self.output_stream.flush()
        
        # Reset lines_printed for next use
        self.lines_printed = 0

