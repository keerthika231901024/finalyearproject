from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.agents.base_agent import BaseAgent
from backend.automation.file_operations import FileOperations
from backend.automation.path_validator import PathValidator
from backend.security.permission_manager import PermissionManager


class FileAgent(BaseAgent):
    """Agent for real Windows filesystem operations with permission control."""

    name = "FileAgent"

    def __init__(self, permission_manager: PermissionManager):
        self.permission_manager = permission_manager
        self.file_ops = FileOperations()

    # WRITE operations (require permission and confirmation)

    def create_folder(self, parent: str, name: str) -> dict[str, Any]:
        """Create a folder."""
        return self.file_ops.create_folder(parent, name).model_dump()

    def create_file(self, parent: str, name: str, content: str = "") -> dict[str, Any]:
        """Create a file."""
        return self.file_ops.create_file(parent, name, content).model_dump()

    def save_pdf(self, parent: str, name: str, content: bytes) -> dict[str, Any]:
        """Save generated PDF bytes without overwriting existing files."""
        return self.file_ops.save_pdf(parent, name, content).model_dump()

    def save_document(self, parent: str, name: str, content: bytes) -> dict[str, Any]:
        """Save a generated PDF/DOCX without overwriting existing files."""
        return self.file_ops.save_document(parent, name, content).model_dump()

    def verify_research_document(self, path: str) -> dict[str, Any]:
        """Verify a saved PDF or DOCX exists and carries the right file signature."""
        if path.lower().endswith(".pdf"):
            result = self.verify_research_pdf(path)
            result["action"] = "verify_research_document"
            return result
        info = self.file_ops.exists(path).model_dump()
        if info["status"] != "COMPLETED" or info["details"].get("type") != "file":
            return {"action": "verify_research_document", "status": "FAILED", "path": path,
                    "verified": False, "error": info.get("error") or "The saved document was not found."}
        resolved = PathValidator.validate_read_path(path)
        with resolved.open("rb") as handle:
            ok = handle.read(4) == b"PK\x03\x04"
        if ok:
            try:
                import zipfile

                with zipfile.ZipFile(resolved) as archive:
                    ok = "word/document.xml" in archive.namelist()
            except zipfile.BadZipFile:
                ok = False
        return {"action": "verify_research_document", "status": "COMPLETED" if ok else "FAILED",
                "path": str(resolved), "verified": ok,
                "error": None if ok else "The saved file is not a valid Word document."}

    def verify_research_pdf(self, path: str) -> dict[str, Any]:
        """Verify that the output exists, is a regular file, and has a PDF signature."""
        result = self.file_ops.exists(path).model_dump()
        if (
            result["status"] != "COMPLETED"
            or not result["details"].get("exists")
            or result["details"].get("type") != "file"
        ):
            return {
                "action": "verify_research_pdf",
                "status": "FAILED",
                "path": result.get("path", path),
                "verified": False,
                "error": result.get("error") or "The generated PDF file was not found.",
            }

        resolved = PathValidator.validate_read_path(path)
        with resolved.open("rb") as saved_file:
            signature = saved_file.read(5)
        if signature != b"%PDF-":
            return {
                "action": "verify_research_pdf",
                "status": "FAILED",
                "path": str(resolved),
                "verified": False,
                "error": "The saved file does not have a valid PDF signature.",
            }
        return {
            "action": "verify_research_pdf",
            "status": "COMPLETED",
            "path": str(resolved),
            "verified": True,
            "details": {"exists": True, "type": "file"},
        }

    def rename_item(self, source: str, new_name: str) -> dict[str, Any]:
        """Rename a file or folder."""
        return self.file_ops.rename_item(source, new_name).model_dump()

    def move_item(self, source: str, destination: str) -> dict[str, Any]:
        """Move a file or folder."""
        return self.file_ops.move_item(source, destination).model_dump()

    def move_files(self, files: list[str], destination_directory: str) -> dict[str, Any]:
        """Move multiple files to a directory."""
        results = []
        for file_path in files:
            result = self.file_ops.move_item(file_path, destination_directory)
            results.append(result.model_dump())

        return {
            "action": "move_files",
            "status": "COMPLETED" if all(r["status"] == "COMPLETED" for r in results) else "PARTIAL",
            "results": results,
            "count": len([r for r in results if r["status"] == "COMPLETED"]),
        }

    def combine_files(self, files: list[str], destination_directory: str, output_name: str | None = None) -> dict[str, Any]:
        """Combine multiple PDF files into a single output file."""
        return self.file_ops.combine_files(files, destination_directory, output_name).model_dump()

    def copy_item(self, source: str, destination: str) -> dict[str, Any]:
        """Copy a file or folder."""
        return self.file_ops.copy_item(source, destination).model_dump()

    def delete_item(self, path: str) -> dict[str, Any]:
        """Delete a file or folder."""
        return self.file_ops.delete_item(path).model_dump()

    def restore_item(self, path: str) -> dict[str, Any]:
        """Restore an item from the Recycle Bin to its original location (undo)."""
        return self.file_ops.restore_item(path).model_dump()

    def discard_created(self, path: str, expected_mtime: float | None = None) -> dict[str, Any]:
        """Undo a creation (only if unchanged / empty); the item goes to the Recycle Bin."""
        return self.file_ops.discard_created(path, expected_mtime).model_dump()

    # READ operations (may require permission to access directory)

    def list_directory(self, directory: str) -> dict[str, Any]:
        """List directory contents."""
        return self.file_ops.list_directory(directory).model_dump()

    def find_files(
        self,
        directory: str,
        pattern: str | None = None,
        extension: str | None = None,
        recursive: bool = True,
    ) -> dict[str, Any]:
        """Find files matching a pattern or extension (e.g. ".pdf")."""
        result = self.file_ops.find_files(directory, pattern or extension).model_dump()
        if not recursive and result["status"] == "COMPLETED":
            base = result.get("path")
            files = [
                f for f in result["details"].get("files", [])
                if str(Path(f["path"]).parent) == str(base)
            ]
            result["details"]["files"] = files
            result["details"]["count"] = len(files)
            result["message"] = f"Found {len(files)} files."
        # Convenience: plain list of paths for downstream tasks.
        result["files"] = [f["path"] for f in result.get("details", {}).get("files", [])]
        return result

    def open_in_explorer(self, path: str) -> dict[str, Any]:
        """Open path in Windows File Explorer."""
        return self.file_ops.open_in_explorer(path).model_dump()

    def exists(self, path: str) -> dict[str, Any]:
        """Check if path exists."""
        return self.file_ops.exists(path).model_dump()

    # Legacy compatibility methods
    def rename_file(self, source: str, new_name: str) -> dict[str, Any]:
        """Legacy: rename a file."""
        return self.rename_item(source, new_name)

    def delete_file(self, source: str) -> dict[str, Any]:
        """Legacy: delete a file."""
        return self.delete_item(source)

    def move_file(self, source: str, destination: str) -> dict[str, Any]:
        """Legacy: move a file."""
        return self.move_item(source, destination)

    def copy_file(self, source: str, destination: str) -> dict[str, Any]:
        """Legacy: copy a file."""
        return self.copy_item(source, destination)

    def verify_file(self, path: str) -> dict[str, Any]:
        """Legacy: verify a file exists."""
        return self.exists(path)

    def verify_folder(self, path: str) -> dict[str, Any]:
        """Legacy: verify a folder exists."""
        return self.exists(path)

    def verify(self, path: str) -> dict[str, Any]:
        """Legacy: verify a path exists."""
        return self.exists(path)

    # Only these methods may be invoked through execute(); anything else
    # (including attributes such as permission_manager) is rejected.
    EXECUTABLE_ACTIONS = frozenset({
        "create_folder", "create_file", "save_pdf", "verify_research_pdf",
        "save_document", "verify_research_document",
        "rename_item", "move_item", "move_files", "combine_files", "copy_item",
        "delete_item", "list_directory", "find_files", "open_in_explorer", "exists",
        "rename_file", "delete_file", "move_file", "copy_file",
        "verify_file", "verify_folder", "verify", "restore_item", "discard_created",
    })

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        """Execute an allowlisted action."""
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
