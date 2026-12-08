"""Real Windows filesystem operations with verification."""

from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from backend.automation.path_validator import PathValidator


def send_to_recycle_bin(path: Path) -> None:
    """Move a file or folder to the Windows Recycle Bin (recoverable delete)."""
    try:
        from win32com.shell import shell, shellcon  # type: ignore
    except ImportError as exc:  # pragma: no cover - non-Windows
        raise OSError("The Windows Recycle Bin is not available on this system") from exc

    flags = (
        shellcon.FOF_ALLOWUNDO
        | shellcon.FOF_NOCONFIRMATION
        | shellcon.FOF_SILENT
        | shellcon.FOF_NOERRORUI
    )
    result, aborted = shell.SHFileOperation(
        (0, shellcon.FO_DELETE, str(path), None, flags, None, None)
    )
    if result != 0 or aborted:
        raise OSError(f"Recycle Bin operation failed (code {result})")


class FileOperationResult:
    """Structured result of a filesystem operation."""

    def __init__(
        self,
        action: str,
        status: str,
        path: Optional[str] = None,
        message: str = "",
        verified: bool = False,
        error: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        self.action = action
        self.status = status
        self.path = path
        self.message = message
        self.verified = verified
        self.error = error
        self.details = details or {}
        self.timestamp = datetime.utcnow().isoformat()

    def model_dump(self) -> dict:
        """Convert to dictionary for API responses."""
        return {
            "action": self.action,
            "status": self.status,
            "path": self.path,
            "message": self.message,
            "verified": self.verified,
            "error": self.error,
            "details": self.details,
            "timestamp": self.timestamp,
        }


class FileOperations:
    """Real Windows filesystem operations with verification."""

    @staticmethod
    def create_folder(parent: str, name: str) -> FileOperationResult:
        """Create a folder with verification."""
        try:
            parent_path = PathValidator.validate_write_path(parent)
            target_path = parent_path / name

            # Check for conflicts
            if target_path.exists():
                return FileOperationResult(
                    action="create_folder",
                    status="FAILED",
                    path=PathValidator.normalize_path(target_path),
                    error=f"Folder already exists: {name}",
                    details={"conflict": True},
                )

            # Create folder
            target_path.mkdir(parents=True, exist_ok=True)

            # Verify creation
            if not target_path.exists() or not target_path.is_dir():
                return FileOperationResult(
                    action="create_folder",
                    status="FAILED",
                    path=PathValidator.normalize_path(target_path),
                    error="Verification failed: folder was not created",
                    verified=False,
                )

            return FileOperationResult(
                action="create_folder",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"Folder '{name}' created successfully.",
                verified=True,
                details={"name": name},
            )

        except Exception as e:
            return FileOperationResult(
                action="create_folder",
                status="FAILED",
                error=str(e),
                details={"parent": parent, "name": name},
            )

    @staticmethod
    def create_file(parent: str, name: str, content: str = "") -> FileOperationResult:
        """Create a file with verification."""
        try:
            parent_path = PathValidator.validate_write_path(parent)
            target_path = parent_path / name

            # Check for conflicts
            if target_path.exists():
                return FileOperationResult(
                    action="create_file",
                    status="FAILED",
                    path=PathValidator.normalize_path(target_path),
                    error=f"File already exists: {name}",
                    details={"conflict": True},
                )

            # Create file
            target_path.write_text(content, encoding="utf-8")

            # Verify creation
            if not target_path.exists() or not target_path.is_file():
                return FileOperationResult(
                    action="create_file",
                    status="FAILED",
                    path=PathValidator.normalize_path(target_path),
                    error="Verification failed: file was not created",
                    verified=False,
                )

            return FileOperationResult(
                action="create_file",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"File '{name}' created successfully.",
                verified=True,
                details={"name": name, "size": len(content)},
            )

        except Exception as e:
            return FileOperationResult(
                action="create_file",
                status="FAILED",
                error=str(e),
                details={"parent": parent, "name": name},
            )

    @staticmethod
    def save_pdf(parent: str, name: str, content: bytes) -> FileOperationResult:
        """Save PDF bytes without overwriting an existing file."""
        created_path: Path | None = None
        try:
            parent_path = PathValidator.validate_write_path(parent)
            if not name.lower().endswith(".pdf") or Path(name).name != name:
                raise ValueError("PDF filename must be a plain .pdf filename")
            if not content.startswith(b"%PDF-"):
                raise ValueError("Content is not a valid PDF document")
            if not parent_path.is_dir():
                raise FileNotFoundError(f"Destination folder does not exist: {parent_path}")

            target_path = parent_path / name
            with target_path.open("xb") as output:
                created_path = target_path
                output.write(content)
                output.flush()

            if not target_path.is_file() or target_path.stat().st_size != len(content):
                target_path.unlink(missing_ok=True)
                raise OSError("Saved PDF failed size verification")

            return FileOperationResult(
                action="save_pdf",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"PDF saved successfully to {target_path}.",
                verified=True,
                details={"size": len(content)},
            )
        except Exception as e:
            error = str(e)
            if created_path is not None and created_path.exists():
                try:
                    created_path.unlink()
                except OSError as cleanup_error:
                    error = f"{error}; partial file cleanup failed: {cleanup_error}"
            return FileOperationResult(
                action="save_pdf",
                status="FAILED",
                error=error,
                details={"parent": parent, "name": name},
            )

    DOCUMENT_SIGNATURES = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}

    @staticmethod
    def save_document(parent: str, name: str, content: bytes) -> FileOperationResult:
        """Save a generated PDF or DOCX without overwriting an existing file."""
        suffix = Path(name).suffix.lower()
        if suffix == ".pdf":
            result = FileOperations.save_pdf(parent, name, content)
            result.action = "save_document"
            return result
        try:
            parent_path = PathValidator.validate_write_path(parent)
            signature = FileOperations.DOCUMENT_SIGNATURES.get(suffix)
            if signature is None or Path(name).name != name:
                raise ValueError("Document name must be a plain .pdf or .docx filename")
            if not content.startswith(signature):
                raise ValueError(f"Content is not a valid {suffix} document")
            if not parent_path.is_dir():
                raise FileNotFoundError(f"Destination folder does not exist: {parent_path}")
            target_path = parent_path / name
            with target_path.open("xb") as output:
                output.write(content)
            if not target_path.is_file() or target_path.stat().st_size != len(content):
                target_path.unlink(missing_ok=True)
                raise OSError("Saved document failed size verification")
            return FileOperationResult(
                action="save_document",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"Document saved to {target_path}.",
                verified=True,
                details={"size": len(content), "format": suffix.lstrip(".")},
            )
        except Exception as e:
            return FileOperationResult(action="save_document", status="FAILED", error=str(e),
                                       details={"parent": parent, "name": name})

    @staticmethod
    def rename_item(source: str, new_name: str) -> FileOperationResult:
        """Rename a file or folder with verification."""
        try:
            source_path = PathValidator.validate_write_path(source)

            if not source_path.exists():
                return FileOperationResult(
                    action="rename_item",
                    status="FAILED",
                    path=PathValidator.normalize_path(source_path),
                    error=f"Item not found: {source}",
                )

            dest_path = source_path.parent / new_name

            # Check for conflicts
            if dest_path.exists():
                return FileOperationResult(
                    action="rename_item",
                    status="FAILED",
                    path=PathValidator.normalize_path(source_path),
                    error=f"Item already exists: {new_name}",
                    details={"conflict": True},
                )

            # Rename
            source_path.rename(dest_path)

            # Verify
            source_exists = source_path.exists()
            dest_exists = dest_path.exists()

            if source_exists or not dest_exists:
                return FileOperationResult(
                    action="rename_item",
                    status="FAILED",
                    error="Verification failed: rename did not complete properly",
                    verified=False,
                )

            item_type = "folder" if dest_path.is_dir() else "file"
            return FileOperationResult(
                action="rename_item",
                status="COMPLETED",
                path=PathValidator.normalize_path(dest_path),
                message=f"{item_type.capitalize()} renamed to '{new_name}'.",
                verified=True,
                details={"old_name": source_path.name, "new_name": new_name},
            )

        except Exception as e:
            return FileOperationResult(
                action="rename_item",
                status="FAILED",
                error=str(e),
                details={"source": source, "new_name": new_name},
            )

    @staticmethod
    def move_item(source: str, destination: str) -> FileOperationResult:
        """Move a file or folder with verification."""
        try:
            source_path = PathValidator.validate_write_path(source)
            dest_path = PathValidator.validate_write_path(destination)

            if not source_path.exists():
                return FileOperationResult(
                    action="move_item",
                    status="FAILED",
                    error=f"Source not found: {source}",
                )

            # If destination is a directory, move into it
            if dest_path.is_dir():
                final_dest = dest_path / source_path.name
            else:
                final_dest = dest_path

            # Check for conflicts
            if final_dest.exists() and final_dest != source_path:
                return FileOperationResult(
                    action="move_item",
                    status="FAILED",
                    error=f"Destination already exists: {final_dest.name}",
                    details={"conflict": True},
                )

            # Ensure destination directory exists
            final_dest.parent.mkdir(parents=True, exist_ok=True)

            # Move
            shutil.move(str(source_path), str(final_dest))

            # Verify
            if source_path.exists():
                return FileOperationResult(
                    action="move_item",
                    status="FAILED",
                    error="Verification failed: source still exists after move",
                    verified=False,
                )

            if not final_dest.exists():
                return FileOperationResult(
                    action="move_item",
                    status="FAILED",
                    error="Verification failed: destination does not exist",
                    verified=False,
                )

            return FileOperationResult(
                action="move_item",
                status="COMPLETED",
                path=PathValidator.normalize_path(final_dest),
                message=f"Item moved to {PathValidator.get_relative_display_path(final_dest)}",
                verified=True,
                details={"source": PathValidator.normalize_path(source_path)},
            )

        except Exception as e:
            return FileOperationResult(
                action="move_item",
                status="FAILED",
                error=str(e),
                details={"source": source, "destination": destination},
            )

    @staticmethod
    def combine_files(files: list[str], destination_directory: str, output_name: str | None = None) -> FileOperationResult:
        """Combine multiple PDF files into one PDF and verify the result."""
        try:
            if not files:
                return FileOperationResult(
                    action="combine_files",
                    status="FAILED",
                    error="No files provided to combine",
                )

            resolved_files = []
            for file_path in files:
                resolved = PathValidator.validate_read_path(file_path)
                if not resolved.exists():
                    return FileOperationResult(
                        action="combine_files",
                        status="FAILED",
                        error=f"File not found: {file_path}",
                    )
                if resolved.suffix.lower() != ".pdf":
                    return FileOperationResult(
                        action="combine_files",
                        status="FAILED",
                        error=f"Unsupported file type for combination: {resolved.name}",
                        details={"file": str(resolved)},
                    )
                resolved_files.append(resolved)

            output_name = output_name or "combined.pdf"
            if not output_name.lower().endswith(".pdf"):
                output_name = f"{output_name}.pdf"

            destination_path = PathValidator.validate_write_path(destination_directory)
            destination_path.mkdir(parents=True, exist_ok=True)
            output_file = destination_path / output_name

            if output_file.exists():
                return FileOperationResult(
                    action="combine_files",
                    status="FAILED",
                    error=f"Output file already exists: {output_name}",
                    details={"path": str(output_file)},
                )

            try:
                from pypdf import PdfReader, PdfWriter
            except ImportError:
                try:
                    from PyPDF2 import PdfReader, PdfWriter
                except ImportError:
                    return FileOperationResult(
                        action="combine_files",
                        status="FAILED",
                        error="PDF combination requires pypdf or PyPDF2 to be installed.",
                    )

            writer = PdfWriter()
            for pdf_file in resolved_files:
                reader = PdfReader(str(pdf_file))
                for page in reader.pages:
                    writer.add_page(page)

            with output_file.open("wb") as target:
                writer.write(target)

            if not output_file.exists() or not output_file.is_file():
                return FileOperationResult(
                    action="combine_files",
                    status="FAILED",
                    error="Verification failed: combined output file was not created",
                    verified=False,
                )

            return FileOperationResult(
                action="combine_files",
                status="COMPLETED",
                path=PathValidator.normalize_path(output_file),
                message=f"Combined {len(resolved_files)} PDF files into {output_name}.",
                verified=True,
                details={
                    "files": [PathValidator.normalize_path(p) for p in resolved_files],
                    "output_name": output_name,
                    "count": len(resolved_files),
                },
            )

        except Exception as e:
            return FileOperationResult(
                action="combine_files",
                status="FAILED",
                error=str(e),
                details={"files": files, "destination_directory": destination_directory, "output_name": output_name},
            )

    @staticmethod
    def copy_item(source: str, destination: str) -> FileOperationResult:
        """Copy a file or folder with verification."""
        try:
            source_path = PathValidator.validate_read_path(source)
            dest_path = PathValidator.validate_write_path(destination)

            if not source_path.exists():
                return FileOperationResult(
                    action="copy_item",
                    status="FAILED",
                    error=f"Source not found: {source}",
                )

            # If destination is a directory, copy into it
            if dest_path.is_dir():
                final_dest = dest_path / source_path.name
            else:
                final_dest = dest_path

            # Check for conflicts
            if final_dest.exists():
                return FileOperationResult(
                    action="copy_item",
                    status="FAILED",
                    error=f"Destination already exists: {final_dest.name}",
                    details={"conflict": True},
                )

            # Ensure destination directory exists
            final_dest.parent.mkdir(parents=True, exist_ok=True)

            # Copy
            if source_path.is_file():
                shutil.copy2(str(source_path), str(final_dest))
            else:
                shutil.copytree(str(source_path), str(final_dest), dirs_exist_ok=False)

            # Verify
            if not final_dest.exists():
                return FileOperationResult(
                    action="copy_item",
                    status="FAILED",
                    error="Verification failed: destination does not exist",
                    verified=False,
                )

            return FileOperationResult(
                action="copy_item",
                status="COMPLETED",
                path=PathValidator.normalize_path(final_dest),
                message=f"Item copied to {PathValidator.get_relative_display_path(final_dest)}",
                verified=True,
                details={"source": PathValidator.normalize_path(source_path)},
            )

        except Exception as e:
            return FileOperationResult(
                action="copy_item",
                status="FAILED",
                error=str(e),
                details={"source": source, "destination": destination},
            )

    @staticmethod
    def delete_item(path: str, permanent: bool = False) -> FileOperationResult:
        """Delete a file or folder with verification.

        By default the item is sent to the Recycle Bin so it can be restored.
        Permanent deletion only happens when explicitly requested.
        """
        try:
            target_path = PathValidator.validate_write_path(path)

            if not target_path.exists():
                return FileOperationResult(
                    action="delete_item",
                    status="FAILED",
                    error=f"Item not found: {path}",
                )

            was_dir = target_path.is_dir()
            if permanent:
                if was_dir:
                    shutil.rmtree(str(target_path))
                else:
                    target_path.unlink()
            else:
                send_to_recycle_bin(target_path)

            if target_path.exists():
                return FileOperationResult(
                    action="delete_item",
                    status="FAILED",
                    error="Verification failed: item still exists after deletion",
                    verified=False,
                )

            item_type = "folder" if was_dir else "file"
            where = "permanently deleted" if permanent else "moved to the Recycle Bin"
            return FileOperationResult(
                action="delete_item",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"{item_type.capitalize()} {where}.",
                verified=True,
                details={"type": item_type, "recycled": not permanent, "reversible": not permanent},
            )

        except Exception as e:
            return FileOperationResult(
                action="delete_item",
                status="FAILED",
                error=str(e),
                details={"path": path},
            )

    @staticmethod
    def list_directory(path: str) -> FileOperationResult:
        """List directory contents."""
        try:
            target_path = PathValidator.validate_read_path(path)

            if not target_path.exists():
                return FileOperationResult(
                    action="list_directory",
                    status="FAILED",
                    error=f"Directory not found: {path}",
                )

            if not target_path.is_dir():
                return FileOperationResult(
                    action="list_directory",
                    status="FAILED",
                    error=f"Not a directory: {path}",
                )

            items = []
            for item in sorted(target_path.iterdir()):
                items.append(
                    {
                        "name": item.name,
                        "path": PathValidator.normalize_path(item),
                        "type": "folder" if item.is_dir() else "file",
                        "size": item.stat().st_size if item.is_file() else None,
                    }
                )

            return FileOperationResult(
                action="list_directory",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"Found {len(items)} items.",
                verified=True,
                details={"items": items, "count": len(items)},
            )

        except Exception as e:
            return FileOperationResult(
                action="list_directory",
                status="FAILED",
                error=str(e),
                details={"path": path},
            )

    @staticmethod
    def find_files(path: str, pattern: Optional[str] = None) -> FileOperationResult:
        """Find files matching a pattern."""
        try:
            target_path = PathValidator.validate_read_path(path)

            if not target_path.exists():
                return FileOperationResult(
                    action="find_files",
                    status="FAILED",
                    error=f"Directory not found: {path}",
                )

            if not target_path.is_dir():
                return FileOperationResult(
                    action="find_files",
                    status="FAILED",
                    error=f"Not a directory: {path}",
                )

            # Find files
            files = []
            if pattern:
                # If pattern is an extension like "pdf" or ".pdf", search for *.pdf
                if not pattern.startswith("*."):
                    if pattern.startswith("."):
                        pattern = f"*{pattern}"  # ".pdf" -> "*.pdf"
                    elif not pattern.startswith("*"):
                        pattern = f"*.{pattern}"  # "pdf" -> "*.pdf"

                files = list(target_path.rglob(pattern))
            else:
                files = [p for p in target_path.rglob("*") if p.is_file()]

            file_info = []
            for f in sorted(files):
                file_info.append(
                    {
                        "name": f.name,
                        "path": PathValidator.normalize_path(f),
                        "size": f.stat().st_size,
                    }
                )

            return FileOperationResult(
                action="find_files",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"Found {len(file_info)} files.",
                verified=True,
                details={"files": file_info, "count": len(file_info)},
            )

        except Exception as e:
            return FileOperationResult(
                action="find_files",
                status="FAILED",
                error=str(e),
                details={"path": path, "pattern": pattern},
            )

    @staticmethod
    def open_in_explorer(path: str) -> FileOperationResult:
        """Open path in Windows File Explorer."""
        try:
            target_path = PathValidator.validate_read_path(path)

            if not target_path.exists():
                return FileOperationResult(
                    action="open_in_explorer",
                    status="FAILED",
                    error=f"Path not found: {path}",
                )

            # Use explorer.exe with safe subprocess call
            if target_path.is_dir():
                subprocess.Popen(["explorer.exe", str(target_path)])
            else:
                # If file, open the containing folder and select the file
                subprocess.Popen(["explorer.exe", f"/select,{target_path}"])

            return FileOperationResult(
                action="open_in_explorer",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message=f"Opened in File Explorer.",
                verified=True,
            )

        except Exception as e:
            return FileOperationResult(
                action="open_in_explorer",
                status="FAILED",
                error=str(e),
                details={"path": path},
            )

    @staticmethod
    def exists(path: str) -> FileOperationResult:
        """Check if path exists."""
        try:
            target_path = PathValidator.validate_read_path(path)
            exists = target_path.exists()

            if not exists:
                return FileOperationResult(
                    action="exists",
                    status="COMPLETED",
                    path=PathValidator.normalize_path(target_path),
                    message="Path does not exist.",
                    verified=True,
                    details={"exists": False},
                )

            return FileOperationResult(
                action="exists",
                status="COMPLETED",
                path=PathValidator.normalize_path(target_path),
                message="Path exists.",
                verified=True,
                details={
                    "exists": True,
                    "type": "folder" if target_path.is_dir() else "file",
                },
            )

        except Exception as e:
            return FileOperationResult(
                action="exists",
                status="FAILED",
                error=str(e),
                details={"path": path},
            )

    # ------------------------------------------------------------ undo support

    @staticmethod
    def restore_item(path: str) -> FileOperationResult:
        """Restore an item AION sent to the Recycle Bin back to its original path."""
        from backend.automation import recycle_bin

        try:
            target = PathValidator.validate_write_path(path)
            restored = recycle_bin.restore(target)
            return FileOperationResult(
                action="restore_item",
                status="COMPLETED",
                path=PathValidator.normalize_path(restored),
                message=f"Restored {restored.name} from the Recycle Bin.",
                verified=restored.exists(),
            )
        except FileExistsError as e:
            return FileOperationResult(action="restore_item", status="SKIPPED", path=path,
                                       message=str(e), error=None)
        except Exception as e:
            return FileOperationResult(action="restore_item", status="FAILED", path=path, error=str(e))

    @staticmethod
    def discard_created(path: str, expected_mtime: float | None = None) -> FileOperationResult:
        """Undo a creation by sending the item to the Recycle Bin.

        Conservative: a folder is only removed when empty, and a file only when
        it has not been modified since AION created it.
        """
        try:
            target = PathValidator.validate_write_path(path)
            if not target.exists():
                return FileOperationResult(action="discard_created", status="SKIPPED", path=path,
                                           message=f"{target.name} no longer exists.")
            if target.is_dir() and any(target.iterdir()):
                return FileOperationResult(action="discard_created", status="SKIPPED",
                                           path=str(target),
                                           message=f"Folder {target.name} is not empty; left in place.")
            if target.is_file() and expected_mtime is not None:
                if abs(target.stat().st_mtime - float(expected_mtime)) > 2:
                    return FileOperationResult(action="discard_created", status="SKIPPED",
                                               path=str(target),
                                               message=f"{target.name} was changed after AION created it; left in place.")
            send_to_recycle_bin(target)
            if target.exists():
                return FileOperationResult(action="discard_created", status="FAILED", path=str(target),
                                           error="Item still exists after removal")
            return FileOperationResult(action="discard_created", status="COMPLETED", path=str(target),
                                       message=f"Removed {target.name} (it is in the Recycle Bin).",
                                       verified=True)
        except Exception as e:
            return FileOperationResult(action="discard_created", status="FAILED", path=path, error=str(e))
