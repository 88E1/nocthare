from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol, Sequence


@dataclass(frozen=True)
class ActionPreview:
    title: str
    summary: str
    risk_level: Optional[str] = None
    risk_reason: Optional[str] = None
    diff: Optional[str] = None


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    message: str = ""


class Action(Protocol):
    def preview(self) -> ActionPreview: ...
    def apply(self) -> ActionResult: ...


@dataclass(frozen=True)
class RunCommandAction:
    command: str

    def preview(self) -> ActionPreview:
        normalized_command = (self.command or "").strip()
        if not normalized_command:
            return ActionPreview(
                title="RunCommand",
                summary="(empty command)",
                risk_level="blocked",
                risk_reason="Empty command"
            )

        try:
            from noct.security import get_command_validator
            validator = get_command_validator()
            is_valid, risk_level, validation_reason = validator.validate(normalized_command)
            if not is_valid:
                return ActionPreview(
                    title="RunCommand",
                    summary=normalized_command,
                    risk_level="blocked",
                    risk_reason=validation_reason or "Blocked",
                )
            return ActionPreview(
                title="RunCommand",
                summary=normalized_command,
                risk_level=risk_level,
                risk_reason=validation_reason,
            )
        except Exception:
            return ActionPreview(title="RunCommand", summary=normalized_command)

    def apply(self) -> ActionResult:
        from noct.utils import run_command_with_output
        exit_code, stdout, stderr = run_command_with_output(self.command)
        return ActionResult(
            ok=exit_code == 0,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
        )


@dataclass(frozen=True)
class WriteFileAction:
    path: Path
    content: str
    encoding: str = "utf-8"
    create_parents: bool = True
    make_backup: bool = True

    def preview(self) -> ActionPreview:
        target_path = self.path
        summary = f"Write file: {target_path}"
        risk_level: Optional[str] = None
        risk_reason: Optional[str] = None

        if target_path.exists() and target_path.is_dir():
            return ActionPreview(
                title="WriteFile",
                summary=summary,
                risk_level="blocked",
                risk_reason="Target path is a directory",
            )

        original_content = ""
        file_existed = target_path.exists()
        if file_existed:
            try:
                original_content = target_path.read_text(encoding=self.encoding, errors="replace")
            except Exception:
                risk_level = "caution"
                risk_reason = "Could not read existing file for diff preview"

        diff_output = _create_unified_diff(
            before=original_content,
            after=self.content,
            fromfile=f"{target_path} (before)" if file_existed else f"{target_path} (new)",
            tofile=f"{target_path} (after)",
        )
        return ActionPreview(
            title="WriteFile",
            summary=summary,
            risk_level=risk_level,
            risk_reason=risk_reason,
            diff=diff_output,
        )

    def apply(self) -> ActionResult:
        target_path = self.path
        if target_path.exists() and target_path.is_dir():
            return ActionResult(
                ok=False,
                exit_code=1,
                stdout="",
                stderr="Target path is a directory",
            )

        if self.create_parents:
            try:
                target_path.parent.mkdir(parents=True, exist_ok=True)
            except Exception as error:
                return ActionResult(
                    ok=False,
                    exit_code=1,
                    stdout="",
                    stderr=f"Failed to create parent directories: {error}",
                )

        if self.make_backup and target_path.exists():
            try:
                from noct.security import backup_file
                backup_file(target_path)
            except Exception:
                pass

        try:
            target_path.write_text(self.content, encoding=self.encoding)
        except Exception as error:
            return ActionResult(
                ok=False,
                exit_code=1,
                stdout="",
                stderr=f"Failed to write file: {error}",
            )

        return ActionResult(
            ok=True,
            exit_code=0,
            stdout="",
            stderr="",
            message=f"Wrote {target_path}",
        )


@dataclass(frozen=True)
class ActionPlan:
    actions: Sequence[Action]

    def preview(self) -> list[ActionPreview]:
        return [action.preview() for action in self.actions]

    def apply(self, *, stop_on_error: bool = True) -> list[ActionResult]:
        results: list[ActionResult] = []
        for action in self.actions:
            result = action.apply()
            results.append(result)
            if stop_on_error and not result.ok:
                break
        return results


def _create_unified_diff(*, before: str, after: str, fromfile: str, tofile: str) -> str:
    before_lines = before.splitlines(keepends=True)
    after_lines = after.splitlines(keepends=True)
    diff_lines = difflib.unified_diff(before_lines, after_lines, fromfile=fromfile, tofile=tofile)
    diff_output = "".join(diff_lines)
    return diff_output if diff_output.strip() else "(no changes)"
