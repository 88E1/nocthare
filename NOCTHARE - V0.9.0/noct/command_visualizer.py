"""Command visualization module for Nocthare.

This module provides comprehensive visualization of shell commands to help users
understand what commands do before executing them. It includes:
- Command structure breakdown
- Flag and argument explanations
- Data flow visualization for pipelines
- Safety warnings for destructive operations
- Execution order for complex commands
"""
import re
from dataclasses import dataclass
from typing import List, Optional, Dict, Tuple

from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.table import Table
from rich.tree import Tree
from rich.syntax import Syntax
from rich import box

console = Console()

# Comprehensive command knowledge base
COMMAND_INFO = {
    "find": {
        "description": "Search for files and directories in a directory hierarchy",
        "purpose": "Locate files based on various criteria like name, type, size, or modification time",
        "flags": {
            "-type f": "Search for regular files only",
            "-type d": "Search for directories only",
            "-name": "Match filename pattern (case-sensitive)",
            "-iname": "Match filename pattern (case-insensitive)",
            "-size": "Filter by file size (e.g., +10M for files larger than 10MB)",
            "-mtime": "Filter by modification time (e.g., -7 for last 7 days)",
            "-maxdepth": "Limit search depth in directory tree",
            "-exec": "Execute command on each found file",
            "-delete": "Delete found files (DANGEROUS)",
        },
        "safety": "safe",
        "safety_note": "Safe unless used with -delete or -exec with destructive commands",
        "example": "find . -type f -name '*.py' searches for Python files",
        "output": "List of matching file paths",
    },
    "grep": {
        "description": "Search for text patterns in files using regular expressions",
        "purpose": "Find lines matching a pattern in one or more files",
        "flags": {
            "-r": "Recursive search through directories",
            "-i": "Case-insensitive pattern matching",
            "-l": "List only filenames containing matches",
            "-n": "Show line numbers with output",
            "-v": "Invert match (show non-matching lines)",
            "-E": "Extended regex (allows |, +, ? without escaping)",
            "-c": "Count matching lines instead of showing them",
            "-A": "Show N lines after each match",
            "-B": "Show N lines before each match",
        },
        "safety": "safe",
        "example": "grep -r 'error' /var/log/ searches for 'error' in log files",
        "output": "Lines from files that match the pattern",
    },
    "rm": {
        "description": "Remove (delete) files or directories",
        "purpose": "Permanently delete files and directories from the filesystem",
        "flags": {
            "-r": "Recursive deletion (required for directories)",
            "-f": "Force deletion without confirmation prompts",
            "-i": "Interactive mode - prompt before each deletion",
            "-rf": "DANGEROUS: Force recursive delete without confirmation",
            "-v": "Verbose mode - show what's being deleted",
        },
        "safety": "destructive",
        "safety_note": "PERMANENT DELETION - Files cannot be recovered!",
        "example": "rm -rf /tmp/old_data deletes directory and all contents",
        "output": "No output unless -v is used; files are deleted",
    },
    "ls": {
        "description": "List directory contents",
        "purpose": "Display files and directories in the current or specified directory",
        "flags": {
            "-l": "Long format with permissions, owner, size, date",
            "-a": "Show hidden files (starting with .)",
            "-h": "Human-readable file sizes (KB, MB, GB)",
            "-t": "Sort by modification time (newest first)",
            "-r": "Reverse sort order",
            "-S": "Sort by file size (largest first)",
            "-R": "Recursive listing of subdirectories",
        },
        "safety": "safe",
        "example": "ls -lah shows all files with details and human-readable sizes",
        "output": "List of files and directories with requested details",
    },
    "cat": {
        "description": "Concatenate and display file contents",
        "purpose": "Read and output the contents of one or more files",
        "flags": {
            "-n": "Number all output lines",
            "-b": "Number non-blank output lines",
            "-s": "Squeeze multiple blank lines into one",
            "-A": "Show all characters including non-printing",
        },
        "safety": "safe",
        "example": "cat file.txt displays the entire content of file.txt",
        "output": "Contents of the file(s) printed to stdout",
    },
    "cp": {
        "description": "Copy files or directories",
        "purpose": "Create a duplicate of files or directories in a new location",
        "flags": {
            "-r": "Recursive copy (required for directories)",
            "-p": "Preserve file attributes (permissions, timestamps)",
            "-i": "Interactive - prompt before overwriting",
            "-u": "Update - copy only when source is newer",
            "-v": "Verbose - show files being copied",
            "-n": "No clobber - don't overwrite existing files",
        },
        "safety": "write",
        "safety_note": "Can overwrite existing files; use -i for safety",
        "example": "cp -r /source/dir /dest/dir copies entire directory",
        "output": "Files are copied to destination",
    },
    "mv": {
        "description": "Move or rename files and directories",
        "purpose": "Change file location or name; original is removed",
        "flags": {
            "-i": "Interactive - prompt before overwriting",
            "-n": "No clobber - don't overwrite existing files",
            "-v": "Verbose - show files being moved",
            "-f": "Force - overwrite without prompting",
        },
        "safety": "write",
        "safety_note": "Original file is removed; can overwrite destinations",
        "example": "mv old.txt new.txt renames the file",
        "output": "File is moved/renamed",
    },
    "mkdir": {
        "description": "Create new directories",
        "purpose": "Make new directories at specified paths",
        "flags": {
            "-p": "Create parent directories as needed (no error if exists)",
            "-m": "Set file mode (permissions) for new directory",
            "-v": "Verbose - print message for each created directory",
        },
        "safety": "write",
        "example": "mkdir -p /path/to/new/dir creates all intermediate directories",
        "output": "New directory is created",
    },
    "chmod": {
        "description": "Change file permissions",
        "purpose": "Modify read, write, and execute permissions for files/directories",
        "flags": {
            "-R": "Recursive - apply to all files in directories",
            "-v": "Verbose - show every file processed",
            "u+x": "Add execute permission for user (owner)",
            "g+w": "Add write permission for group",
            "o-r": "Remove read permission for others",
            "777": "Read, write, execute for all (INSECURE)",
        },
        "safety": "write",
        "safety_note": "Incorrect permissions can make files inaccessible or insecure",
        "example": "chmod +x script.sh makes the script executable",
        "output": "File permissions are changed",
    },
    "chown": {
        "description": "Change file owner and group",
        "purpose": "Modify the user and/or group that owns a file or directory",
        "flags": {
            "-R": "Recursive - apply to all files in directories",
            "-v": "Verbose - output info for every file processed",
        },
        "safety": "write",
        "safety_note": "Requires root/sudo; can affect file access",
        "example": "chown user:group file.txt changes owner to user and group",
        "output": "File ownership is changed",
    },
    "awk": {
        "description": "Pattern scanning and text processing language",
        "purpose": "Process and analyze text files, extract columns, perform calculations",
        "flags": {
            "-F": "Set field separator (default is whitespace)",
            "-v": "Set a variable",
        },
        "safety": "safe",
        "example": "awk '{print $1}' file.txt prints first column",
        "output": "Processed text based on the awk program",
    },
    "sed": {
        "description": "Stream editor for filtering and transforming text",
        "purpose": "Perform text transformations on input stream or files",
        "flags": {
            "-i": "Edit files in-place (modifies original)",
            "-e": "Add script to commands to execute",
            "-n": "Suppress automatic printing",
            "s/old/new/": "Substitute 'old' with 'new'",
            "s/old/new/g": "Global substitute (all occurrences)",
        },
        "safety": "safe",
        "safety_note": "With -i flag, modifies files in place",
        "example": "sed 's/foo/bar/g' file.txt replaces all 'foo' with 'bar'",
        "output": "Transformed text",
    },
    "xargs": {
        "description": "Build and execute commands from standard input",
        "purpose": "Convert input into arguments for other commands",
        "flags": {
            "-n": "Max arguments per command line",
            "-I": "Replace string in command",
            "-P": "Run commands in parallel (max processes)",
            "-0": "Handle null-terminated input (safe for filenames)",
        },
        "safety": "safe",
        "safety_note": "Safety depends on the command being executed",
        "example": "find . -name '*.txt' | xargs rm deletes all .txt files",
        "output": "Executes specified command with input as arguments",
    },
    "wc": {
        "description": "Count lines, words, and characters in files",
        "purpose": "Get statistics about text file content",
        "flags": {
            "-l": "Count only lines",
            "-w": "Count only words",
            "-c": "Count only bytes",
            "-m": "Count only characters",
        },
        "safety": "safe",
        "example": "wc -l file.txt counts lines in the file",
        "output": "Count(s) based on flags used",
    },
    "sort": {
        "description": "Sort lines of text files",
        "purpose": "Arrange lines in specified order (alphabetical, numerical, etc.)",
        "flags": {
            "-r": "Reverse sort order",
            "-n": "Numerical sort",
            "-u": "Unique - remove duplicates",
            "-k": "Sort by specific column/field",
            "-t": "Set field separator",
        },
        "safety": "safe",
        "example": "sort -n numbers.txt sorts numerically",
        "output": "Sorted lines of text",
    },
    "uniq": {
        "description": "Filter adjacent duplicate lines",
        "purpose": "Remove or report repeated lines (must be sorted first)",
        "flags": {
            "-c": "Count occurrences of each line",
            "-d": "Show only duplicate lines",
            "-u": "Show only unique lines",
            "-i": "Case-insensitive comparison",
        },
        "safety": "safe",
        "example": "sort file.txt | uniq removes duplicate lines",
        "output": "Filtered lines without adjacent duplicates",
    },
    "tar": {
        "description": "Archive utility for creating and extracting archives",
        "purpose": "Bundle multiple files into one archive file, optionally compressed",
        "flags": {
            "-c": "Create new archive",
            "-x": "Extract files from archive",
            "-z": "Compress/decompress with gzip",
            "-j": "Compress/decompress with bzip2",
            "-f": "Specify archive filename",
            "-v": "Verbose - list files processed",
            "-t": "List contents of archive",
        },
        "safety": "write",
        "safety_note": "Extraction can overwrite files; check contents with -t first",
        "example": "tar -czf archive.tar.gz files/ creates compressed archive",
        "output": "Archive file created or files extracted",
    },
    "git": {
        "description": "Distributed version control system",
        "purpose": "Track changes in source code and collaborate on software projects",
        "flags": {
            "status": "Show working tree status",
            "add": "Stage files for commit",
            "commit": "Record changes to repository",
            "push": "Upload local commits to remote",
            "pull": "Download and merge remote changes",
            "clone": "Create local copy of remote repository",
        },
        "safety": "safe",
        "safety_note": "Some commands (push --force, reset --hard) can be destructive",
        "example": "git commit -m 'message' records staged changes",
        "output": "Depends on subcommand used",
    },
    "docker": {
        "description": "Platform for developing, shipping, and running applications in containers",
        "purpose": "Manage containerized applications",
        "flags": {
            "run": "Create and start a new container",
            "ps": "List running containers",
            "stop": "Stop running container",
            "rm": "Remove container",
            "images": "List downloaded images",
            "-d": "Run in detached mode (background)",
            "-p": "Publish container ports to host",
        },
        "safety": "write",
        "safety_note": "Can consume system resources; some commands remove containers/images",
        "example": "docker run -d -p 80:80 nginx runs nginx container",
        "output": "Depends on subcommand used",
    },
    "curl": {
        "description": "Transfer data from or to a server using various protocols",
        "purpose": "Download files, make HTTP requests, test APIs",
        "flags": {
            "-O": "Save output to file with remote name",
            "-o": "Save output to specified filename",
            "-L": "Follow redirects",
            "-X": "Specify request method (GET, POST, etc.)",
            "-H": "Add custom header",
            "-d": "Send data in POST request",
        },
        "safety": "safe",
        "safety_note": "Downloads execute arbitrary code if piped to shell",
        "example": "curl -O https://example.com/file.zip downloads file",
        "output": "File content or HTTP response",
    },
    "wget": {
        "description": "Non-interactive network downloader",
        "purpose": "Download files from web servers",
        "flags": {
            "-O": "Save with specified filename",
            "-c": "Continue interrupted download",
            "-r": "Recursive download",
            "-P": "Set download directory",
        },
        "safety": "safe",
        "example": "wget https://example.com/file.zip downloads file",
        "output": "Downloaded file saved to disk",
    },
    "head": {
        "description": "Output the first part of files",
        "purpose": "Display the beginning of files (default: first 10 lines)",
        "flags": {
            "-n": "Number of lines to show",
            "-c": "Number of bytes to show",
        },
        "safety": "safe",
        "example": "head -n 20 file.txt shows first 20 lines",
        "output": "First N lines of the file",
    },
    "tail": {
        "description": "Output the last part of files",
        "purpose": "Display the end of files (default: last 10 lines)",
        "flags": {
            "-n": "Number of lines to show",
            "-f": "Follow file (show new lines as appended)",
            "-F": "Follow file even if rotated/renamed",
        },
        "safety": "safe",
        "example": "tail -f /var/log/app.log monitors log file in real-time",
        "output": "Last N lines of the file",
    },
    "ps": {
        "description": "Report process status",
        "purpose": "Display currently running processes",
        "flags": {
            "aux": "Show all processes with details",
            "-ef": "Full format listing of all processes",
            "-u": "Show processes for specific user",
        },
        "safety": "safe",
        "example": "ps aux shows all running processes",
        "output": "List of processes with details",
    },
    "kill": {
        "description": "Terminate processes by sending signals",
        "purpose": "Stop running processes",
        "flags": {
            "-9": "Force kill (SIGKILL - cannot be caught)",
            "-15": "Graceful termination (SIGTERM - default)",
            "-l": "List available signals",
        },
        "safety": "write",
        "safety_note": "Can terminate critical system processes",
        "example": "kill -9 1234 forcefully terminates process 1234",
        "output": "Signal sent to process",
    },
    "ssh": {
        "description": "OpenSSH remote login client",
        "purpose": "Connect to remote machines securely",
        "flags": {
            "-p": "Specify port number",
            "-i": "Specify identity file (private key)",
            "-L": "Local port forwarding",
            "-R": "Remote port forwarding",
        },
        "safety": "safe",
        "example": "ssh user@hostname connects to remote server",
        "output": "Remote shell session",
    },
    "scp": {
        "description": "Secure copy (remote file copy program)",
        "purpose": "Copy files between hosts over SSH",
        "flags": {
            "-r": "Recursive copy",
            "-P": "Specify port",
            "-i": "Specify identity file",
        },
        "safety": "write",
        "example": "scp file.txt user@host:/path copies file to remote",
        "output": "File transferred to destination",
    },
    "df": {
        "description": "Report file system disk space usage",
        "purpose": "Show available and used disk space on mounted filesystems",
        "flags": {
            "-h": "Human-readable sizes",
            "-T": "Show filesystem type",
            "-i": "Show inode information",
        },
        "safety": "safe",
        "example": "df -h shows disk usage in MB/GB",
        "output": "Disk space statistics",
    },
    "du": {
        "description": "Estimate file space usage",
        "purpose": "Display disk usage of files and directories",
        "flags": {
            "-h": "Human-readable sizes",
            "-s": "Summary (total for each argument)",
            "-a": "Show size of all files, not just directories",
            "--max-depth": "Limit directory depth",
        },
        "safety": "safe",
        "example": "du -sh * shows size of each item in current directory",
        "output": "Disk usage statistics",
    },
    "echo": {
        "description": "Display a line of text",
        "purpose": "Print text to standard output",
        "flags": {
            "-n": "Don't output trailing newline",
            "-e": "Enable interpretation of backslash escapes",
        },
        "safety": "safe",
        "example": "echo 'Hello World' prints the text",
        "output": "Text displayed on stdout",
    },
    "pwd": {
        "description": "Print working directory",
        "purpose": "Show the current directory path",
        "safety": "safe",
        "example": "pwd shows current location in filesystem",
        "output": "Absolute path of current directory",
    },
    "cd": {
        "description": "Change directory",
        "purpose": "Navigate to different directories in the filesystem",
        "safety": "safe",
        "example": "cd /home/user changes to user's home directory",
        "output": "Working directory is changed",
    },
}


@dataclass
class CommandPart:
    """Represents a part of a parsed command."""

    command: str
    args: List[str]
    flags: List[str]
    input_source: Optional[str] = None
    output_target: Optional[str] = None
    redirect_type: Optional[str] = None  # '>', '>>', '<', '2>', '&>'


@dataclass
class ParsedCommand:
    """Represents a parsed shell command structure."""

    parts: List[CommandPart]
    operators: List[str]  # '|', '&&', '||', ';'
    has_pipes: bool = False
    has_redirects: bool = False
    has_logical_ops: bool = False


class CommandParser:
    """Parses shell commands into structured components."""

    def parse(self, command: str) -> ParsedCommand:
        """
        Parse a shell command into structured components.

        Args:
            command: The shell command to parse

        Returns:
            ParsedCommand object with parsed structure
        """
        command = command.strip()

        # Detect operators
        operators = []
        has_pipes = "|" in command
        has_redirects = bool(re.search(r"[<>]", command))
        has_logical_ops = bool(re.search(r"&&|\|\|", command))

        # Split by pipes first (preserve other operators)
        if has_pipes:
            parts_str = re.split(r"\s*\|\s*", command)
            operators = ["|"] * (len(parts_str) - 1)
        elif has_logical_ops:
            # Split by logical operators
            parts_str = re.split(r"\s*(&&|\|\|)\s*", command)
            operators = [op for op in parts_str[1::2]]
            parts_str = parts_str[0::2]
        else:
            parts_str = [command]
            # Check for semicolon
            if ";" in command:
                parts_str = re.split(r"\s*;\s*", command)
                operators = [";"] * (len(parts_str) - 1)

        parts = []
        for part_str in parts_str:
            part = self._parse_command_part(part_str.strip())
            parts.append(part)

        return ParsedCommand(
            parts=parts,
            operators=operators,
            has_pipes=has_pipes,
            has_redirects=has_redirects,
            has_logical_ops=has_logical_ops,
        )

    def _parse_command_part(self, part: str) -> CommandPart:
        """Parse a single command part."""
        # Handle redirects
        redirect_match = re.search(r"(\d*[><&]?>>?)\s+(\S+)", part)
        redirect_type = None
        output_target = None
        input_source = None

        if redirect_match:
            redirect_type = redirect_match.group(1)
            target = redirect_match.group(2)
            if redirect_type.startswith("<"):
                input_source = target
            else:
                output_target = target
            # Remove redirect from command
            part = re.sub(r"\s*\d*[><&]?>>?\s+\S+", "", part)

        # Handle input redirect
        input_match = re.search(r"<\s+(\S+)", part)
        if input_match:
            input_source = input_match.group(1)
            part = re.sub(r"<\s+\S+", "", part)

        # Split into tokens
        tokens = self._tokenize(part)
        if not tokens:
            return CommandPart(
                command="",
                args=[],
                flags=[],
                input_source=input_source,
                output_target=output_target,
                redirect_type=redirect_type,
            )

        # Handle sudo/doas prefix - the real command is the next token
        command_prefixes = {"sudo", "doas", "pkexec", "su"}
        prefix = None
        command_idx = 0
        
        if tokens[0].lower() in command_prefixes:
            prefix = tokens[0]
            # Find the actual command (skip any sudo flags like -u, -E, etc.)
            for i, token in enumerate(tokens[1:], start=1):
                if not token.startswith("-"):
                    command_idx = i
                    break
            else:
                # All remaining tokens are flags, use sudo as command
                command_idx = 0
        
        command = tokens[command_idx] if command_idx < len(tokens) else ""
        
        # If we had a prefix, include it in the command display
        if prefix and command_idx > 0:
            command = f"{prefix} {command}"
        
        args = []
        flags = []

        # Process tokens after the command
        remaining_tokens = tokens[command_idx + 1:] if command_idx < len(tokens) else []
        for token in remaining_tokens:
            if token.startswith("-"):
                flags.append(token)
            else:
                args.append(token)

        return CommandPart(
            command=command,
            args=args,
            flags=flags,
            input_source=input_source,
            output_target=output_target,
            redirect_type=redirect_type,
        )

    def _tokenize(self, text: str) -> List[str]:
        """Tokenize command string, handling quotes."""
        tokens = []
        current = ""
        in_quotes = False
        quote_char = None

        for char in text:
            if char in ('"', "'") and (not in_quotes or char == quote_char):
                if in_quotes and char == quote_char:
                    in_quotes = False
                    quote_char = None
                else:
                    in_quotes = True
                    quote_char = char
                current += char
            elif char == " " and not in_quotes:
                if current.strip():
                    tokens.append(current.strip())
                current = ""
            else:
                current += char

        if current.strip():
            tokens.append(current.strip())

        return tokens


class CommandVisualizer:
    """Generates ASCII visualizations of shell commands."""

    def __init__(self, style: str = "ascii", use_emoji: bool = None):
        """
        Initialize visualizer.

        Args:
            style: Visualization style ('ascii', 'unicode', 'minimal')
            use_emoji: Whether to use emoji (auto-detect if None)
        """
        self.parser = CommandParser()
        self.style = style
        
        # Auto-detect emoji support (disable on Windows by default)
        if use_emoji is None:
            import platform
            self.use_emoji = platform.system() != "Windows"
        else:
            self.use_emoji = use_emoji

    def visualize(self, command: str) -> Text:
        """
        Generate comprehensive visualization for a command.

        Args:
            command: The shell command to visualize

        Returns:
            Rich Text object with formatted visualization
        """
        if not command or not command.strip():
            return Text("No command to visualize.", style="yellow")

        parsed = self.parser.parse(command)

        # Create output text object
        output = Text()

        # Add command display at top
        sep = "-" if not self.use_emoji else "━"
        output.append(sep * 60 + "\n", style="cyan")
        output.append("COMMAND: ", style="bold cyan")
        output.append(f"{command}\n", style="bold white")
        output.append(sep * 60 + "\n\n", style="cyan")

        # Choose visualization type based on structure
        if parsed.has_pipes:
            viz = self._pipeline_visualization(parsed, command)
        elif parsed.has_redirects:
            viz = self._redirect_visualization(parsed)
        elif len(parsed.parts) == 1:
            viz = self._simple_visualization(parsed.parts[0], command)
        else:
            viz = self._complex_visualization(parsed)

        return viz

    def _simple_visualization(self, part: CommandPart, full_command: str) -> Text:
        """Generate comprehensive visualization for a simple command."""
        output = Text()
        
        # Get command info
        info = self._get_command_info(part.command)
        
        # 1. COMMAND OVERVIEW
        if self.use_emoji:
            output.append("╔════ COMMAND OVERVIEW ════╗\n", style="bold cyan")
            bar = "║"
            close = "╚" + "═" * 26 + "╝\n\n"
        else:
            output.append("+==== COMMAND OVERVIEW ====+\n", style="bold cyan")
            bar = "|"
            close = "+=========================="+ "=+\n\n"
        
        output.append(f"{bar} Command: ", style="cyan")
        output.append(f"{part.command}\n", style="bold yellow")
        
        if info:
            output.append(f"{bar} Purpose: ", style="cyan")
            output.append(f"{info.get('purpose', info.get('description', 'Unknown'))}\n", style="white")
            output.append(f"{bar} Output:  ", style="cyan")
            output.append(f"{info.get('output', 'Depends on command')}\n", style="white")
        
        output.append(close, style="cyan")
        
        # 2. SAFETY ASSESSMENT
        safety = info.get("safety", "unknown") if info else "unknown"
        safety_colors = {
            "safe": "green",
            "write": "yellow",
            "destructive": "red",
            "unknown": "white"
        }
        safety_symbols = {
            "safe": "OK" if not self.use_emoji else "✓",
            "write": "!" if not self.use_emoji else "⚠",
            "destructive": "!!" if not self.use_emoji else "⚠⚠",
            "unknown": "?"
        }
        
        safety_icon = "[SAFETY]" if not self.use_emoji else "🛡️"
        output.append(f"{safety_icon}  SAFETY: ", style="bold")
        output.append(f"{safety_symbols.get(safety, '?')} {safety.upper()}", 
                     style=f"bold {safety_colors.get(safety, 'white')}")
        output.append("\n")
        
        if info and "safety_note" in info:
            output.append(f"   {info['safety_note']}\n", style=safety_colors.get(safety, "white"))
        output.append("\n")
        
        # 3. COMMAND BREAKDOWN - Create a table
        if part.flags or part.args:
            if self.use_emoji:
                output.append("┌─── COMMAND BREAKDOWN ───┐\n", style="bold magenta")
                bar = "│"
                close = "└" + "─" * 25 + "┘\n\n"
                arrow = " → "
            else:
                output.append("+--- COMMAND BREAKDOWN ---+\n", style="bold magenta")
                bar = "|"
                close = "+" + "-" * 25 + "+\n\n"
                arrow = " -> "
            
            # Flags breakdown
            if part.flags:
                output.append(f"{bar} FLAGS:\n", style="magenta")
                for flag in part.flags:
                    output.append(f"{bar}   {flag}", style="bold cyan")
                    # Get flag description if available
                    if info and "flags" in info:
                        flag_desc = info["flags"].get(flag, 
                                    info["flags"].get(flag.split()[0], ""))
                        if flag_desc:
                            output.append(f"{arrow}{flag_desc}", style="dim white")
                    output.append("\n")
            
            # Arguments breakdown
            if part.args:
                output.append(f"{bar} ARGUMENTS:\n", style="magenta")
                for i, arg in enumerate(part.args, 1):
                    output.append(f"{bar}   [{i}] {arg}", style="green")
                    # Try to infer argument type
                    arg_type = self._infer_argument_type(arg)
                    output.append(f" ({arg_type})\n", style="dim white")
            
            output.append(close, style="magenta")
        
        # 4. EXECUTION FLOW
        flow_icon = "[FLOW]" if not self.use_emoji else "🔄"
        output.append(f"{flow_icon} EXECUTION FLOW:\n", style="bold blue")
        
        if self.use_emoji:
            output.append("   ┌────────────────────┐\n", style="blue")
            output.append("   │  START            │\n", style="blue")
            output.append("   └────────┬───────────┘\n", style="blue")
            output.append("            ↓\n", style="blue")
            output.append("   ┌────────────────────┐\n", style="green")
            output.append(f"   │  {part.command:^18}  │\n", style="bold green")
            output.append("   └────────┬───────────┘\n", style="green")
            output.append("            ↓\n", style="green")
        else:
            output.append("   +--------------------+\n", style="blue")
            output.append("   |  START            |\n", style="blue")
            output.append("   +--------+-----------+\n", style="blue")
            output.append("            |\n", style="blue")
            output.append("            v\n", style="blue")
            output.append("   +--------------------+\n", style="green")
            output.append(f"   |  {part.command:^18}  |\n", style="bold green")
            output.append("   +--------+-----------+\n", style="green")
            output.append("            |\n", style="green")
            output.append("            v\n", style="green")
        
        bullet = "*" if not self.use_emoji else "•"
        if info:
            output.append(f"   {bullet} {info.get('description', 'Process')}\n", style="white")
            if part.flags:
                output.append(f"   {bullet} Apply {len(part.flags)} flag(s)\n", style="cyan")
            if part.args:
                output.append(f"   {bullet} Process {len(part.args)} argument(s)\n", style="green")
        
        if self.use_emoji:
            output.append("            ↓\n", style="blue")
            output.append("   ┌────────────────────┐\n", style="blue")
            output.append("   │  COMPLETE         │\n", style="blue")
            output.append("   └────────────────────┘\n\n", style="blue")
        else:
            output.append("            |\n", style="blue")
            output.append("            v\n", style="blue")
            output.append("   +--------------------+\n", style="blue")
            output.append("   |  COMPLETE         |\n", style="blue")
            output.append("   +--------------------+\n\n", style="blue")
        
        # 5. EXAMPLE (if available)
        if info and "example" in info:
            example_icon = "[EX]" if not self.use_emoji else "💡"
            output.append(f"{example_icon} EXAMPLE:\n", style="bold yellow")
            output.append(f"   {info['example']}\n\n", style="dim white")
        
        return output

    def _pipeline_visualization(self, parsed: ParsedCommand, full_command: str) -> Text:
        """Generate comprehensive visualization for piped commands."""
        output = Text()
        
        num_parts = len(parsed.parts)
        
        # 1. PIPELINE OVERVIEW
        if self.use_emoji:
            output.append("╔════ PIPELINE ANALYSIS ════╗\n", style="bold cyan")
            bar = "║"
            close = "╚" + "═" * 27 + "╝\n\n"
        else:
            output.append("+==== PIPELINE ANALYSIS ====+\n", style="bold cyan")
            bar = "|"
            close = "+" + "=" * 27 + "+\n\n"
        
        output.append(f"{bar} Stages: {num_parts}\n", style="cyan")
        output.append(f"{bar} Type: Data Pipeline (using |)\n", style="cyan")
        output.append(close, style="cyan")
        
        # 2. VISUAL DATA FLOW
        flow_icon = "[DATA FLOW]" if not self.use_emoji else "📊"
        output.append(f"{flow_icon} DATA FLOW DIAGRAM:\n\n", style="bold yellow")
        
        # Create flow with boxes and arrows
        for i, part in enumerate(parsed.parts):
            # Stage number and command box
            output.append(f"  Stage {i+1}:\n", style="bold magenta")
            
            if self.use_emoji:
                output.append("  ┌─────────────────────────────────┐\n", style="cyan")
                output.append("  │ ", style="cyan")
                output.append(f"{part.command:^31}", style="bold yellow")
                output.append(" │\n", style="cyan")
                
                if part.flags:
                    flags_str = " ".join(part.flags[:2])
                    if len(flags_str) > 29:
                        flags_str = flags_str[:26] + "..."
                    output.append("  │ ", style="cyan")
                    output.append(f"{flags_str:^31}", style="cyan")
                    output.append(" │\n", style="cyan")
                
                output.append("  └─────────────────────────────────┘\n", style="cyan")
            else:
                output.append("  +---------------------------------+\n", style="cyan")
                output.append("  | ", style="cyan")
                output.append(f"{part.command:^31}", style="bold yellow")
                output.append(" |\n", style="cyan")
                
                if part.flags:
                    flags_str = " ".join(part.flags[:2])
                    if len(flags_str) > 29:
                        flags_str = flags_str[:26] + "..."
                    output.append("  | ", style="cyan")
                    output.append(f"{flags_str:^31}", style="cyan")
                    output.append(" |\n", style="cyan")
                
                output.append("  +---------------------------------+\n", style="cyan")
            
            # Get command info
            info = self._get_command_info(part.command)
            if info:
                arrow = "->" if not self.use_emoji else "→"
                output.append(f"    {arrow} {info.get('purpose', info.get('description', ''))}\n", 
                            style="dim white")
            
            # Arrow to next stage (unless last)
            if i < num_parts - 1:
                if self.use_emoji:
                    output.append("\n           │ pipe (|)\n", style="green")
                    output.append("           │ stdout → stdin\n", style="green")
                    output.append("           ▼\n\n", style="green")
                else:
                    output.append("\n           | pipe (|)\n", style="green")
                    output.append("           | stdout -> stdin\n", style="green")
                    output.append("           v\n\n", style="green")
        
        output.append("\n")
        
        # 3. DETAILED STAGE BREAKDOWN
        detail_icon = "[DETAILS]" if not self.use_emoji else "🔍"
        output.append(f"{detail_icon} STAGE-BY-STAGE BREAKDOWN:\n\n", style="bold blue")
        
        for i, part in enumerate(parsed.parts, 1):
            info = self._get_command_info(part.command)
            
            output.append(f"  [{i}] {part.command}", style="bold yellow")
            if part.flags:
                output.append(f" {' '.join(part.flags)}", style="cyan")
            if part.args:
                output.append(f" {' '.join(part.args)}", style="green")
            output.append("\n")
            
            if info:
                output.append(f"      Purpose: {info.get('purpose', 'Process data')}\n", 
                            style="white")
                output.append(f"      Input:   ", style="white")
                if i == 1:
                    if part.args:
                        output.append(f"{part.args[0]}\n", style="green")
                    else:
                        output.append("Command arguments\n", style="dim white")
                else:
                    output.append("Previous command output\n", style="dim white")
                
                output.append(f"      Output:  ", style="white")
                if i < num_parts:
                    output.append("Passed to next command\n", style="dim white")
                else:
                    output.append(f"{info.get('output', 'Final result')}\n", style="green")
            
            output.append("\n")
        
        # 4. DATA TRANSFORMATION SUMMARY
        transform_icon = "[TRANSFORM]" if not self.use_emoji else "⚡"
        output.append(f"{transform_icon} DATA TRANSFORMATION:\n", style="bold green")
        output.append(f"   Input: ", style="white")
        first_part = parsed.parts[0]
        if first_part.args:
            output.append(f"{first_part.args[0]}\n", style="cyan")
        else:
            output.append("stdin or arguments\n", style="dim white")
        
        output.append(f"   Transformations: {num_parts} stage(s)\n", style="white")
        
        output.append(f"   Final Output: ", style="white")
        last_info = self._get_command_info(parsed.parts[-1].command)
        if last_info:
            output.append(f"{last_info.get('output', 'Processed data')}\n", style="green")
        else:
            output.append("Processed data\n", style="dim white")
        
        output.append("\n")
        
        # 5. SAFETY CHECK
        dangerous = any(
            self._get_command_info(p.command).get("safety") in ["destructive", "write"]
            if self._get_command_info(p.command) else False
            for p in parsed.parts
        )
        
        warn_icon = "!" if not self.use_emoji else "⚠️"
        ok_icon = "OK" if not self.use_emoji else "✓"
        
        if dangerous:
            output.append(f"{warn_icon}  SAFETY WARNING: ", style="bold red")
            output.append("This pipeline contains commands that modify/delete data!\n", style="red")
        else:
            output.append(f"{ok_icon} SAFETY: ", style="bold green")
            output.append("This pipeline is read-only\n", style="green")
        
        return output

    def _redirect_visualization(self, parsed: ParsedCommand) -> Text:
        """Generate visualization for commands with redirects."""
        output = Text()
        part = parsed.parts[0]
        
        # 1. REDIRECTION OVERVIEW
        output.append("╔════ I/O REDIRECTION ════╗\n", style="bold cyan")
        
        if part.input_source:
            output.append("║ Input:  ", style="cyan")
            output.append(f"< {part.input_source}\n", style="green")
        
        if part.output_target:
            redirect_type = "Append" if part.redirect_type and ">>" in part.redirect_type else "Write"
            output.append("║ Output: ", style="cyan")
            output.append(f"{part.redirect_type} {part.output_target} ({redirect_type})\n", 
                        style="yellow" if redirect_type == "Write" else "green")
        
        output.append("╚" + "═" * 25 + "╝\n\n", style="cyan")
        
        # 2. VISUAL FLOW
        io_icon = "[I/O]" if not self.use_emoji else "📂"
        output.append(f"{io_icon} I/O FLOW DIAGRAM:\n\n", style="bold yellow")
        
        # Input source
        if part.input_source:
            output.append("  ┌─────────────────────┐\n", style="green")
            output.append(f"  │ INPUT: {part.input_source:^12} │\n", style="green")
            output.append("  └──────────┬──────────┘\n", style="green")
            output.append("             │\n", style="green")
            output.append("             │ < (stdin)\n", style="green")
            output.append("             ▼\n", style="green")
        
        # Command box
        output.append("  ┌──────────────────────────┐\n", style="cyan")
        output.append("  │ COMMAND:", style="cyan")
        output.append(f" {part.command:^16}", style="bold yellow")
        output.append(" │\n", style="cyan")
        
        if part.flags:
            flags_str = " ".join(part.flags[:2])
            output.append("  │ ", style="cyan")
            output.append(f"{flags_str:^24}", style="cyan")
            output.append(" │\n", style="cyan")
        
        output.append("  └─────────────┬────────────┘\n", style="cyan")
        
        # Output target
        if part.output_target:
            output.append("                │\n", style="yellow")
            redirect_symbol = ">>" if part.redirect_type and ">>" in part.redirect_type else ">"
            output.append(f"                │ {redirect_symbol} (stdout)\n", style="yellow")
            output.append("                ▼\n", style="yellow")
            output.append("  ┌──────────────────────────┐\n", style="yellow")
            output.append(f"  │ OUTPUT: {part.output_target[:16]:^16} │\n", style="yellow")
            output.append("  └──────────────────────────┘\n", style="yellow")
        
        output.append("\n")
        
        # 3. EXPLANATION
        info_icon = "[INFO]" if not self.use_emoji else "ℹ️"
        output.append(f"{info_icon}  EXPLANATION:\n", style="bold blue")
        
        if part.input_source:
            output.append(f"   • Reads data FROM: {part.input_source}\n", style="white")
        
        info = self._get_command_info(part.command)
        if info:
            output.append(f"   • Processes with: {part.command} - {info.get('description', '')}\n", 
                        style="white")
        
        if part.output_target:
            if part.redirect_type and ">>" in part.redirect_type:
                output.append(f"   • APPENDS output TO: {part.output_target} (preserves existing content)\n", 
                            style="green")
            else:
                output.append(f"   • WRITES output TO: {part.output_target} (overwrites if exists!)\n", 
                            style="yellow")
        
        output.append("\n")
        
        # 4. SAFETY WARNING for output redirects
        if part.output_target and part.redirect_type and ">" in part.redirect_type and ">>" not in part.redirect_type:
            warn_icon = "!" if not self.use_emoji else "⚠️"
            output.append(f"{warn_icon}  WARNING: ", style="bold yellow")
            output.append(f"Using '>' will OVERWRITE {part.output_target} if it exists!\n", style="yellow")
            output.append("   Use '>>' to append instead.\n", style="dim white")
        
        return output

    def _complex_visualization(self, parsed: ParsedCommand) -> Text:
        """Generate visualization for complex commands with logical operators."""
        output = Text()
        
        num_parts = len(parsed.parts)
        
        # 1. COMPLEX COMMAND OVERVIEW
        output.append("╔════ COMPLEX COMMAND ════╗\n", style="bold cyan")
        output.append(f"║ Steps: {num_parts}\n", style="cyan")
        
        # Identify operator types
        has_and = "&&" in parsed.operators
        has_or = "||" in parsed.operators
        has_seq = ";" in parsed.operators
        
        op_type = []
        if has_and:
            op_type.append("Conditional (&&)")
        if has_or:
            op_type.append("Fallback (||)")
        if has_seq:
            op_type.append("Sequential (;)")
        
        output.append(f"║ Type: {', '.join(op_type)}\n", style="cyan")
        output.append("╚" + "═" * 25 + "╝\n\n", style="cyan")
        
        # 2. EXECUTION FLOW
        flow_icon = "[FLOW]" if not self.use_emoji else "🔄"
        output.append(f"{flow_icon} EXECUTION FLOW:\n\n", style="bold yellow")
        
        for i, (part, op) in enumerate(zip(parsed.parts, parsed.operators + [None])):
            # Step box
            output.append(f"  Step {i+1}:\n", style="bold magenta")
            output.append("  ┌─────────────────────────────┐\n", style="cyan")
            output.append("  │ ", style="cyan")
            output.append(f"{part.command:^27}", style="bold yellow")
            output.append(" │\n", style="cyan")
            
            if part.flags or part.args:
                content = " ".join(part.flags[:1] + part.args[:1])
                if len(content) > 25:
                    content = content[:22] + "..."
                output.append("  │ ", style="cyan")
                output.append(f"{content:^27}", style="dim white")
                output.append(" │\n", style="cyan")
            
            output.append("  └─────────────────────────────┘\n", style="cyan")
            
            # Get command info
            info = self._get_command_info(part.command)
            if info:
                output.append(f"    {info.get('description', '')}\n", style="dim white")
            
            # Operator explanation
            if op:
                output.append("\n          |\n", style="blue")
                
                op_info = {
                    "&&": ("AND", "Execute ONLY if previous command succeeded (exit code 0)", "green"),
                    "||": ("OR", "Execute ONLY if previous command failed (exit code non-zero)", "yellow"),
                    ";": ("THEN", "Execute REGARDLESS of previous command result", "blue"),
                }
                
                op_name, op_desc, op_color = op_info.get(op, (op, "Continue", "white"))
                
                output.append(f"          {op} ", style=f"bold {op_color}")
                output.append(f"({op_name})\n", style=op_color)
                output.append(f"          {op_desc}\n", style=f"dim {op_color}")
                output.append("          |\n", style="blue")
                output.append("          ▼\n\n", style="blue")
        
        output.append("\n")
        
        # 3. STEP-BY-STEP BREAKDOWN
        detail_icon = "[DETAILS]" if not self.use_emoji else "📋"
        output.append(f"{detail_icon} DETAILED BREAKDOWN:\n\n", style="bold blue")
        
        for i, (part, op) in enumerate(zip(parsed.parts, parsed.operators + [None]), 1):
            info = self._get_command_info(part.command)
            safety = info.get("safety", "unknown") if info else "unknown"
            
            if self.use_emoji:
                safety_icon = {
                    "safe": "✓",
                    "write": "⚠",
                    "destructive": "⚠⚠",
                    "unknown": "?"
                }.get(safety, "?")
            else:
                safety_icon = {
                    "safe": "OK",
                    "write": "!",
                    "destructive": "!!",
                    "unknown": "?"
                }.get(safety, "?")
            
            output.append(f"  [{i}] {part.command}", style="bold yellow")
            if part.flags:
                output.append(f" {' '.join(part.flags)}", style="cyan")
            if part.args:
                output.append(f" {' '.join(part.args[:2])}", style="green")
            output.append(f" {safety_icon}\n", style="white")
            
            if info:
                output.append(f"      {info.get('purpose', '')}\n", style="dim white")
            
            if op:
                output.append(f"      Operator: {op} → ", style="white")
                if op == "&&":
                    output.append("Next command runs only if this succeeds\n", style="green")
                elif op == "||":
                    output.append("Next command runs only if this fails\n", style="yellow")
                elif op == ";":
                    output.append("Next command runs regardless of result\n", style="blue")
            
            output.append("\n")
        
        # 4. EXECUTION SCENARIOS
        scenario_icon = "[SCENARIOS]" if not self.use_emoji else "🎯"
        output.append(f"{scenario_icon} EXECUTION SCENARIOS:\n", style="bold green")
        
        if "&&" in parsed.operators:
            output.append("   • All commands before '&&' must succeed for the chain to continue\n", 
                        style="white")
        if "||" in parsed.operators:
            output.append("   • Commands after '||' only run if previous commands fail\n", 
                        style="white")
        if ";" in parsed.operators:
            output.append("   • Commands separated by ';' always run in sequence\n", 
                        style="white")
        
        output.append("\n")
        
        # 5. SAFETY ASSESSMENT
        dangerous_parts = [
            (i+1, p.command) 
            for i, p in enumerate(parsed.parts)
            if self._get_command_info(p.command) and 
            self._get_command_info(p.command).get("safety") in ["destructive", "write"]
        ]
        
        warn_icon = "!" if not self.use_emoji else "⚠️"
        ok_icon = "OK" if not self.use_emoji else "✓"
        
        if dangerous_parts:
            output.append(f"{warn_icon}  SAFETY WARNING:\n", style="bold red")
            for step_num, cmd in dangerous_parts:
                output.append(f"   Step {step_num}: '{cmd}' can modify/delete data\n", style="red")
        else:
            output.append(f"{ok_icon} SAFETY: All commands are read-only\n", style="green")
        
        return output

    def _get_command_info(self, command: str) -> Optional[dict]:
        """Get information about a command from knowledge base."""
        # Remove path if present
        command = command.split("/")[-1]
        return COMMAND_INFO.get(command)
    
    def _infer_argument_type(self, arg: str) -> str:
        """Infer the type of an argument based on its pattern."""
        # Remove quotes
        arg = arg.strip('"\'')
        
        # Check for various patterns
        if arg.startswith("/") or arg.startswith("./") or arg.startswith("../"):
            return "path"
        elif arg.startswith("http://") or arg.startswith("https://") or arg.startswith("ftp://"):
            return "URL"
        elif "." in arg and not arg.startswith("-"):
            # Could be file with extension
            ext = arg.split(".")[-1]
            if len(ext) <= 5 and ext.isalnum():
                return f"file (.{ext})"
            return "file"
        elif arg.startswith("-"):
            return "flag"
        elif arg.isdigit():
            return "number"
        elif "*" in arg or "?" in arg or "[" in arg:
            return "glob pattern"
        elif "=" in arg:
            return "assignment"
        else:
            return "string"

    def visualize_with_panel(self, command: str) -> Panel:
        """
        Generate visualization wrapped in a Rich Panel.

        Args:
            command: The shell command to visualize

        Returns:
            Rich Panel with visualization
        """
        visualization = self.visualize(command)
        title_icon = "" if not self.use_emoji else "🔍 "
        return Panel(
            visualization,
            title=f"[bold cyan]{title_icon}Command Visualization[/bold cyan]",
            subtitle="[dim]Understanding what the command does[/dim]",
            border_style="cyan",
            padding=(1, 2),
        )

