from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Sequence

from ..config import cfg


@dataclass
class FileSnapshot:
    original_path: str
    backup_path: str
    checksum: str
    size: int
    existed: bool
    timestamp: str


@dataclass
class Checkpoint:
    checkpoint_id: str
    session_id: str
    timestamp: str
    description: str
    files: list[FileSnapshot]
    commands: list[str]

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, data: str) -> "Checkpoint":
        parsed = json.loads(data)
        parsed["files"] = [FileSnapshot(**f) for f in parsed.get("files", [])]
        return cls(**parsed)


class CheckpointManager:
    def __init__(
        self,
        backup_dir: Optional[Path] = None,
        session_id: Optional[str] = None,
        retention_days: int = 7,
    ) -> None:
        self.backup_dir = backup_dir or Path(cfg.get("CHECKPOINT_DIR", "~/.noct/checkpoints")).expanduser()
        self.session_id = session_id or str(uuid.uuid4())[:8]
        self.retention_days = retention_days

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self._files_dir = self.backup_dir / "files"
        self._files_dir.mkdir(exist_ok=True)
        self._checkpoints_dir = self.backup_dir / "checkpoints"
        self._checkpoints_dir.mkdir(exist_ok=True)

        self._session_files: list[FileSnapshot] = []
        self._session_commands: list[str] = []

    def _compute_checksum(self, path: Path) -> str:
        if not path.exists():
            return ""
        sha256 = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256.update(chunk)
        return sha256.hexdigest()

    def backup_file(self, path: Path, description: str = "") -> Optional[FileSnapshot]:
        path = path.resolve()
        existed = path.exists()

        if not existed:
            snapshot = FileSnapshot(
                original_path=str(path),
                backup_path="",
                checksum="",
                size=0,
                existed=False,
                timestamp=datetime.now().isoformat(),
            )
            self._session_files.append(snapshot)
            return snapshot

        checksum = self._compute_checksum(path)
        CHECKSUM_PREFIX_LENGTH = 16
        backup_name = f"{checksum[:CHECKSUM_PREFIX_LENGTH]}_{path.name}"
        backup_path = self._files_dir / backup_name

        if not backup_path.exists():
            try:
                shutil.copy2(path, backup_path)
            except Exception:
                return None

        snapshot = FileSnapshot(
            original_path=str(path),
            backup_path=str(backup_path),
            checksum=checksum,
            size=path.stat().st_size,
            existed=True,
            timestamp=datetime.now().isoformat(),
        )
        self._session_files.append(snapshot)
        return snapshot

    def record_command(self, command: str) -> None:
        self._session_commands.append(command)

    def create_checkpoint(self, description: str = "") -> Checkpoint:
        CHECKPOINT_ID_LENGTH = 12
        checkpoint = Checkpoint(
            checkpoint_id=str(uuid.uuid4())[:CHECKPOINT_ID_LENGTH],
            session_id=self.session_id,
            timestamp=datetime.now().isoformat(),
            description=description or f"Checkpoint at {datetime.now().strftime('%H:%M:%S')}",
            files=list(self._session_files),
            commands=list(self._session_commands),
        )

        checkpoint_file = self._checkpoints_dir / f"{checkpoint.checkpoint_id}.json"
        checkpoint_file.write_text(checkpoint.to_json(), encoding="utf-8")

        return checkpoint

    def list_checkpoints(self, session_id: Optional[str] = None) -> list[Checkpoint]:
        checkpoints = []
        for cp_file in self._checkpoints_dir.glob("*.json"):
            try:
                checkpoint = Checkpoint.from_json(cp_file.read_text(encoding="utf-8"))
                if session_id is None or checkpoint.session_id == session_id:
                    checkpoints.append(checkpoint)
            except Exception:
                pass
        return sorted(checkpoints, key=lambda c: c.timestamp, reverse=True)

    def get_checkpoint(self, checkpoint_id: str) -> Optional[Checkpoint]:
        cp_file = self._checkpoints_dir / f"{checkpoint_id}.json"
        if not cp_file.exists():
            return None
        try:
            return Checkpoint.from_json(cp_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def rollback(self, checkpoint_id: str) -> tuple[bool, list[str]]:
        checkpoint = self.get_checkpoint(checkpoint_id)
        if not checkpoint:
            return False, [f"Checkpoint {checkpoint_id} not found"]

        restored = []
        errors = []

        for snapshot in checkpoint.files:
            original = Path(snapshot.original_path)

            if not snapshot.existed:
                if original.exists():
                    try:
                        original.unlink()
                        restored.append(f"Deleted: {original}")
                    except Exception as delete_error:
                        errors.append(f"Failed to delete {original}: {delete_error}")
            else:
                backup = Path(snapshot.backup_path)
                if backup.exists():
                    try:
                        shutil.copy2(backup, original)
                        restored.append(f"Restored: {original}")
                    except Exception as restore_error:
                        errors.append(f"Failed to restore {original}: {restore_error}")
                else:
                    errors.append(f"Backup not found for {original}")

        if errors:
            return False, errors
        return True, restored

    def apply_retention_policy(self) -> int:
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        deleted = 0

        for cp_file in self._checkpoints_dir.glob("*.json"):
            try:
                checkpoint = Checkpoint.from_json(cp_file.read_text(encoding="utf-8"))
                cp_time = datetime.fromisoformat(checkpoint.timestamp)
                if cp_time < cutoff:
                    cp_file.unlink()
                    deleted += 1
            except Exception:
                pass

        return deleted

    def get_session_summary(self) -> dict:
        return {
            "session_id": self.session_id,
            "files_backed_up": len(self._session_files),
            "commands_recorded": len(self._session_commands),
            "files": [s.original_path for s in self._session_files],
        }


_checkpoint_manager: Optional[CheckpointManager] = None


def get_checkpoint_manager() -> CheckpointManager:
    global _checkpoint_manager
    if _checkpoint_manager is None:
        _checkpoint_manager = CheckpointManager()
    return _checkpoint_manager
