"""Path validation and normalization for safe filesystem operations.

Every path an agent touches is canonicalised here first: user-friendly names
("Downloads/Reports") are expanded, ``..`` segments, symbolic links and
junctions are resolved, and the *resolved* location is what permission and
protection checks are applied to. A link inside Downloads that points into
C:\\Windows is therefore judged as C:\\Windows.
"""

from __future__ import annotations

import fnmatch
import os
import stat
import tempfile
from pathlib import Path


_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

# Names and patterns that commonly hold credentials or private keys. Matching
# paths are treated as HIGH risk and always need explicit confirmation.
_SENSITIVE_DIR_NAMES = {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker"}
_SENSITIVE_FILE_PATTERNS = (
    "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*",
    "*.pem", "*.key", "*.pfx", "*.p12", "*.kdbx", "*.ovpn",
    ".env", ".env.*", "*credentials*", "*secret*", ".git-credentials",
    ".npmrc", ".pypirc", ".netrc", "_netrc", "wallet.dat",
    "ntuser.dat*", "login data", "cookies", "web data",
)


class PathValidator:
    """Validates and normalizes filesystem paths for security."""

    # Kept for backward compatibility; the effective list is protected_roots().
    PROTECTED_DIRECTORIES = {
        "C:\\Windows",
        "C:\\System32",
        "C:\\Program Files",
        "C:\\Program Files (x86)",
        "C:\\ProgramData",
    }

    # Allowed base directories for user file operations
    ALLOWED_USER_DIRECTORIES = {
        Path.home() / "Downloads",
        Path.home() / "Documents",
        Path.home() / "Desktop",
        Path.home(),
    }

    # ------------------------------------------------------------------ roots

    @staticmethod
    def friendly_directories() -> dict[str, Path]:
        home = Path.home()
        return {
            "downloads": home / "Downloads",
            "documents": home / "Documents",
            "desktop": home / "Desktop",
            "pictures": home / "Pictures",
            "music": home / "Music",
            "videos": home / "Videos",
            "home": home,
        }

    @staticmethod
    def protected_roots() -> list[Path]:
        """System and application locations AION must never modify or read."""
        roots: list[Path] = [Path(p) for p in PathValidator.PROTECTED_DIRECTORIES]
        for var in ("SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)",
                    "ProgramW6432", "ProgramData"):
            value = os.environ.get(var)
            if value:
                roots.append(Path(value))
        home = Path.home()
        roots.append(home / "AppData")
        for var in ("APPDATA", "LOCALAPPDATA"):
            value = os.environ.get(var)
            if value:
                roots.append(Path(value))
        # Wherever the database actually lives (AION_DB_PATH may move it).
        db_override = os.environ.get("AION_DB_PATH")
        if db_override:
            roots.append(Path(db_override).resolve().parent)
        # AION's own database and configuration: an agent must not be able to
        # edit the store that holds its own permission grants.
        project_root = Path(__file__).resolve().parents[2]
        roots.append(project_root / "database")
        roots.append(project_root / ".env")
        for drive_dir in ("$Recycle.Bin", "System Volume Information", "Recovery"):
            roots.append(Path(os.environ.get("SystemDrive", "C:") + "\\") / drive_dir)
        return roots

    @staticmethod
    def critical_user_roots() -> list[Path]:
        """Folders that may be used but never deleted, moved or renamed themselves."""
        home = Path.home()
        return [home, *PathValidator.friendly_directories().values()]

    # ------------------------------------------------------------- resolution

    @staticmethod
    def resolve_user_path(path_str: str) -> Path:
        """
        Convert user-friendly path notation to a canonical absolute path.

        Examples:
            "Downloads" -> "C:\\Users\\User\\Downloads"
            "Downloads/AI2" -> "C:\\Users\\User\\Downloads\\AI2"
            "~/Documents" -> "C:\\Users\\User\\Documents"
        Relative paths are interpreted relative to the user's home folder,
        never relative to the backend's working directory.
        """
        if path_str is None or not str(path_str).strip():
            raise ValueError("Path cannot be empty")
        path_str = str(path_str).strip().strip('"')
        if "\x00" in path_str:
            raise ValueError("Path contains a null byte")

        home = Path.home()
        if path_str == "~" or path_str.startswith(("~/", "~\\")):
            path_str = str(home) + path_str[1:]
        if path_str.startswith(("./", ".\\")):
            path_str = path_str[2:] or "."

        parts = [p for p in path_str.replace("\\", "/").split("/")]
        base = PathValidator.friendly_directories().get(parts[0].lower()) if parts else None

        if base is not None:
            rest = [p for p in parts[1:] if p]
            resolved = base.joinpath(*rest) if rest else base
        else:
            resolved = Path(path_str)

        if not resolved.is_absolute():
            resolved = home / resolved

        try:
            resolved = resolved.resolve()  # follows links/junctions, removes ".."
        except (OSError, RuntimeError):
            resolved = Path(os.path.abspath(resolved))

        return resolved

    @staticmethod
    def _unresolved_absolute(path_str: str) -> Path:
        """Absolute path *without* following links, for link detection."""
        home = Path.home()
        text = str(path_str).strip().strip('"')
        if text == "~" or text.startswith(("~/", "~\\")):
            text = str(home) + text[1:]
        parts = text.replace("\\", "/").split("/")
        base = PathValidator.friendly_directories().get(parts[0].lower()) if parts else None
        if base is not None:
            rest = [p for p in parts[1:] if p]
            candidate = base.joinpath(*rest) if rest else base
        else:
            candidate = Path(text)
        if not candidate.is_absolute():
            candidate = home / candidate
        return Path(os.path.abspath(candidate))

    # ------------------------------------------------------------- predicates

    @staticmethod
    def _is_within(path: Path, root: Path) -> bool:
        p = os.path.normcase(os.path.abspath(path))
        r = os.path.normcase(os.path.abspath(root))
        return p == r or p.startswith(r.rstrip("\\/") + os.sep)

    @staticmethod
    def is_within(path: Path, root: Path) -> bool:
        return PathValidator._is_within(path, root)

    @staticmethod
    def same_path(a: Path, b: Path) -> bool:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))

    @staticmethod
    def is_reparse_point(path: Path) -> bool:
        """True for symbolic links and Windows junctions/mount points."""
        try:
            st = os.lstat(path)
        except OSError:
            return False
        if stat.S_ISLNK(st.st_mode):
            return True
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)

    @staticmethod
    def link_components(path_str: str) -> list[str]:
        """Existing components of the *unresolved* path that are links/junctions."""
        found: list[str] = []
        try:
            current = PathValidator._unresolved_absolute(path_str)
        except Exception:
            return found
        for candidate in [current, *current.parents]:
            if candidate.exists() or os.path.lexists(candidate):
                if PathValidator.is_reparse_point(candidate):
                    found.append(str(candidate))
        return found

    @staticmethod
    def is_path_traversal_attempt(path: Path) -> bool:
        """Detect unresolved parent references in a path string."""
        return ".." in Path(str(path)).parts

    @staticmethod
    def protected_exemptions() -> list[Path]:
        """Locations inside a protected root that are still ordinary user scratch space."""
        return [Path(tempfile.gettempdir()).resolve()]

    @staticmethod
    def is_protected(path: Path) -> bool:
        """Check if path is in a protected system or application directory."""
        try:
            exemptions = PathValidator.protected_exemptions()
            for root in PathValidator.protected_roots():
                if not PathValidator._is_within(path, root):
                    continue
                # An exemption only lifts protection when it is a more specific
                # location inside this root (e.g. AppData\Local\Temp).
                if any(
                    PathValidator._is_within(ex, root) and PathValidator._is_within(path, ex)
                    for ex in exemptions
                ):
                    continue
                return True
            return False
        except Exception:
            return True  # fail closed

    @staticmethod
    def is_drive_root(path: Path) -> bool:
        return Path(os.path.abspath(path)).parent == Path(os.path.abspath(path))

    @staticmethod
    def is_critical_user_root(path: Path) -> bool:
        return any(PathValidator.same_path(path, root) for root in PathValidator.critical_user_roots())

    @staticmethod
    def is_sensitive(path: Path) -> bool:
        """Heuristic detection of credential, key and browser-profile files."""
        parts_lower = [p.lower() for p in Path(path).parts]
        if any(part in _SENSITIVE_DIR_NAMES for part in parts_lower):
            return True
        name = Path(path).name.lower()
        return any(fnmatch.fnmatch(name, pattern) for pattern in _SENSITIVE_FILE_PATTERNS)

    @staticmethod
    def validate_name(name: str) -> str:
        """Validate a single file/folder name (no separators, no reserved names)."""
        if name is None or not str(name).strip():
            raise ValueError("Name cannot be empty")
        name = str(name).strip()
        if any(sep in name for sep in ("/", "\\", ":", "\x00")):
            raise ValueError(f"Name must not contain path separators: {name}")
        if name in {".", ".."}:
            raise ValueError("Name cannot be '.' or '..'")
        if any(c in name for c in '<>"|?*'):
            raise ValueError(f"Name contains characters Windows does not allow: {name}")
        if name.split(".")[0].upper() in _WINDOWS_RESERVED_NAMES:
            raise ValueError(f"'{name}' is a reserved Windows device name")
        if len(name) > 255:
            raise ValueError("Name is longer than 255 characters")
        return name

    # ------------------------------------------------------------- validators

    @staticmethod
    def validate_write_path(path: str) -> Path:
        """
        Validate that a path is safe for write operations.

        Returns the resolved path.
        Raises ValueError if path is invalid or unsafe.
        """
        try:
            resolved = PathValidator.resolve_user_path(path)
        except Exception as e:
            raise ValueError(f"Invalid path: {e}")

        if PathValidator.is_protected(resolved):
            raise ValueError(f"Access denied: {resolved} is a protected system directory")

        if PathValidator.is_path_traversal_attempt(resolved):
            raise ValueError(f"Path traversal detected: {path}")

        return resolved

    @staticmethod
    def validate_read_path(path: str) -> Path:
        """
        Validate that a path is safe for read operations.

        Returns the resolved path.
        Raises ValueError if path is invalid or unsafe.
        """
        return PathValidator.validate_write_path(path)

    @staticmethod
    def normalize_path(path: Path) -> str:
        """Return normalized path string maintaining backslashes on Windows."""
        return str(path)

    @staticmethod
    def get_relative_display_path(path: Path) -> str:
        """Get a user-friendly relative path for display."""
        try:
            return str(Path(path).relative_to(Path.home())).replace("\\", "/")
        except ValueError:
            return PathValidator.normalize_path(Path(path))
