"""SystemAgent: read-only health report of the computer (CPU, memory, disks,
battery, heaviest programs) and folder-size analysis. It never changes or
terminates anything.
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import psutil

from backend.agents.base_agent import BaseAgent
from backend.automation.path_validator import PathValidator

_GB = 1024 ** 3


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} PB"


def system_snapshot(top: int = 8) -> dict[str, Any]:
    cpu = psutil.cpu_percent(interval=0.5)
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disks = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        disks.append({"mount": part.mountpoint, "fstype": part.fstype, "total_gb": round(usage.total / _GB, 1),
                      "free_gb": round(usage.free / _GB, 1), "percent": usage.percent})
    battery = None
    try:
        b = psutil.sensors_battery()
        if b is not None:
            battery = {"percent": round(b.percent), "plugged_in": bool(b.power_plugged),
                       "minutes_left": None if b.secsleft in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN)
                       else int(b.secsleft // 60)}
    except Exception:  # noqa: BLE001 - not all machines expose a battery
        battery = None

    procs = []
    for p in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            mem = p.info["memory_info"].rss if p.info.get("memory_info") else 0
            procs.append((mem, p.info["pid"], p.info.get("name") or "?"))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    # Group by program name so a browser with 30 processes shows as one entry.
    grouped: dict[str, dict[str, Any]] = {}
    for mem, pid, name in procs:
        g = grouped.setdefault(name, {"name": name, "memory_mb": 0.0, "processes": 0})
        g["memory_mb"] += mem / 1_048_576
        g["processes"] += 1
    heaviest = sorted(grouped.values(), key=lambda g: -g["memory_mb"])[:top]
    for g in heaviest:
        g["memory_mb"] = round(g["memory_mb"], 1)

    boot = datetime.fromtimestamp(psutil.boot_time())
    uptime_hours = round((time.time() - psutil.boot_time()) / 3600, 1)

    warnings: list[str] = []
    score = 100
    if cpu > 85:
        warnings.append(f"CPU is busy ({cpu:.0f}%).")
        score -= 20
    if memory.percent > 85:
        warnings.append(f"Memory is almost full ({memory.percent:.0f}%). Closing "
                        f"{heaviest[0]['name'] if heaviest else 'large programs'} would help.")
        score -= 25
    for d in disks:
        if d["percent"] > 90:
            warnings.append(f"Drive {d['mount']} is {d['percent']:.0f}% full ({d['free_gb']} GB free).")
            score -= 20
    if battery and not battery["plugged_in"] and battery["percent"] < 20:
        warnings.append(f"Battery is low ({battery['percent']}%).")
        score -= 10
    if uptime_hours > 24 * 7:
        warnings.append(f"The PC has been running for {uptime_hours / 24:.0f} days; a restart can free resources.")
        score -= 5

    return {
        "cpu": {"percent": cpu, "cores": psutil.cpu_count(logical=False), "threads": psutil.cpu_count()},
        "memory": {"percent": memory.percent, "used_gb": round(memory.used / _GB, 1),
                   "total_gb": round(memory.total / _GB, 1), "available_gb": round(memory.available / _GB, 1)},
        "swap": {"percent": swap.percent, "total_gb": round(swap.total / _GB, 1)},
        "disks": disks,
        "battery": battery,
        "heaviest_programs": heaviest,
        "boot_time": boot.isoformat(timespec="seconds"),
        "uptime_hours": uptime_hours,
        "health_score": max(0, score),
        "warnings": warnings,
    }


class SystemAgent(BaseAgent):
    name = "SystemAgent"

    def system_health(self) -> dict[str, Any]:
        snap = system_snapshot()
        status = "good" if snap["health_score"] >= 80 else "fair" if snap["health_score"] >= 55 else "needs attention"
        return {
            "action": "system_health",
            "status": "COMPLETED",
            "message": (f"PC health is {status} (score {snap['health_score']}/100). CPU {snap['cpu']['percent']:.0f}%, "
                        f"memory {snap['memory']['percent']:.0f}%."
                        + (" " + " ".join(snap["warnings"]) if snap["warnings"] else "")),
            **snap,
        }

    def folder_size_report(self, directory: str, top: int = 10) -> dict[str, Any]:
        folder = PathValidator.validate_read_path(directory)
        if not folder.is_dir():
            raise ValueError(f"Folder not found: {directory}")
        top = max(3, min(int(top or 10), 50))
        children: dict[str, int] = {}
        largest: list[tuple[int, str]] = []
        total = 0
        count = 0
        deadline = time.monotonic() + 20
        truncated = False
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
            rel = Path(root).relative_to(folder).parts
            bucket = rel[0] if rel else "(files in this folder)"
            for name in files:
                try:
                    size = os.path.getsize(os.path.join(root, name))
                except OSError:
                    continue
                total += size
                count += 1
                children[bucket] = children.get(bucket, 0) + size
                largest.append((size, os.path.join(root, name)))
                if len(largest) > top * 4:
                    largest = sorted(largest, reverse=True)[:top]
            if time.monotonic() > deadline:
                truncated = True
                break
        largest = sorted(largest, reverse=True)[:top]
        return {
            "action": "folder_size_report",
            "status": "COMPLETED",
            "path": str(folder),
            "message": f"{folder.name} holds {_human(total)} in {count} file(s)"
                       + (" (scan stopped after 20 s)" if truncated else "") + ".",
            "total_bytes": total,
            "file_count": count,
            "truncated": truncated,
            "subfolders": [{"name": k, "bytes": v, "size": _human(v)}
                           for k, v in sorted(children.items(), key=lambda kv: -kv[1])[:top]],
            "largest_files": [{"path": p, "bytes": s, "size": _human(s)} for s, p in largest],
            "files": [p for _, p in largest],
        }

    EXECUTABLE_ACTIONS = frozenset({"system_health", "folder_size_report"})

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
