from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class ActionRule:
    name: str
    capability: str
    agent: str
    destructive: bool = False


class AllowedActionRegistry:
    def __init__(self) -> None:
        self._rules: Dict[str, ActionRule] = {
            "create_folder": ActionRule("create_folder", "file_access", "FileAgent"),
            "create_file": ActionRule("create_file", "file_access", "FileAgent"),
            "combine_files": ActionRule("combine_files", "file_access", "FileAgent"),
            "find_files": ActionRule("find_files", "file_access", "FileAgent"),
            "list_directory": ActionRule("list_directory", "file_access", "FileAgent"),
            "move_file": ActionRule("move_file", "file_access", "FileAgent"),
            "move_item": ActionRule("move_item", "file_access", "FileAgent"),
            "copy_item": ActionRule("copy_item", "file_access", "FileAgent"),
            "exists": ActionRule("exists", "file_access", "FileAgent"),
            "move_files": ActionRule("move_files", "file_access", "FileAgent"),
            "copy_file": ActionRule("copy_file", "file_access", "FileAgent"),
            "rename_item": ActionRule("rename_item", "file_access", "FileAgent"),
            "rename_file": ActionRule("rename_file", "file_access", "FileAgent"),
            "delete_file": ActionRule("delete_file", "file_access", "FileAgent", True),
            "delete_item": ActionRule("delete_item", "file_access", "FileAgent", True),
            "open_in_explorer": ActionRule("open_in_explorer", "file_access", "FileAgent"),
            "open_application": ActionRule(
                "open_application", "application_access", "ApplicationAgent"
            ),
            "open_url": ActionRule("open_url", "browser_access", "BrowserAgent"),
            "search_web": ActionRule("search_web", "browser_access", "BrowserAgent"),
            "download_file": ActionRule("download_file", "browser_access", "BrowserAgent"),
            "research_web": ActionRule("research_web", "browser_access", "BrowserAgent"),
            "generate_research_pdf": ActionRule(
                "generate_research_pdf", "document_generation", "ResearchReportAgent"
            ),
            "save_pdf": ActionRule("save_pdf", "file_access", "FileAgent"),
            "save_document": ActionRule("save_document", "file_access", "FileAgent"),
            "verify_research_document": ActionRule("verify_research_document", "file_access", "FileAgent"),
            "collect_research_sources": ActionRule(
                "collect_research_sources", "browser_access", "BrowserAgent"
            ),
            "verify_research_pdf": ActionRule("verify_research_pdf", "file_access", "FileAgent"),
            "verify": ActionRule("verify", "file_access", "FileAgent"),
            # Undo steps
            "restore_item": ActionRule("restore_item", "file_access", "FileAgent"),
            "discard_created": ActionRule("discard_created", "file_access", "FileAgent"),
            # Organizer
            "preview_organization": ActionRule("preview_organization", "file_read", "OrganizerAgent"),
            "organize_directory": ActionRule("organize_directory", "file_access", "OrganizerAgent"),
            # Duplicates
            "find_duplicates": ActionRule("find_duplicates", "file_read", "DuplicateAgent"),
            "remove_duplicates": ActionRule("remove_duplicates", "file_delete", "DuplicateAgent", True),
            # Documents
            "summarize_document": ActionRule("summarize_document", "file_read", "DocumentAgent"),
            "ask_document": ActionRule("ask_document", "file_read", "DocumentAgent"),
            "compare_documents": ActionRule("compare_documents", "file_read", "DocumentAgent"),
            # System (read-only)
            "system_health": ActionRule("system_health", "system_info", "SystemAgent"),
            "folder_size_report": ActionRule("folder_size_report", "file_read", "SystemAgent"),
            # Search
            "smart_search": ActionRule("smart_search", "file_read", "SearchAgent"),
            "search_file_contents": ActionRule("search_file_contents", "file_read", "SearchAgent"),
            # Everyday agents
            "play_music": ActionRule("play_music", "file_read", "MediaAgent"),
            "play_youtube": ActionRule("play_youtube", "browser_access", "MediaAgent"),
            "media_control": ActionRule("media_control", "device_control", "MediaAgent"),
            "list_applications": ActionRule("list_applications", "app_catalog", "ApplicationAgent"),
            "set_volume": ActionRule("set_volume", "device_control", "SettingsAgent"),
            "set_brightness": ActionRule("set_brightness", "device_control", "SettingsAgent"),
            "set_dark_mode": ActionRule("set_dark_mode", "device_control", "SettingsAgent"),
            "open_settings_page": ActionRule("open_settings_page", "device_control", "SettingsAgent"),
            "take_screenshot": ActionRule("take_screenshot", "file_access", "SettingsAgent"),
            "set_reminder": ActionRule("set_reminder", "reminders", "ReminderAgent"),
            "set_timer": ActionRule("set_timer", "reminders", "ReminderAgent"),
            "list_reminders": ActionRule("list_reminders", "reminders", "ReminderAgent"),
            "cancel_reminder": ActionRule("cancel_reminder", "reminders", "ReminderAgent"),
            "restore_reminder": ActionRule("restore_reminder", "reminders", "ReminderAgent"),
            "add_note": ActionRule("add_note", "notes", "NotesAgent"),
            "show_notes": ActionRule("show_notes", "notes", "NotesAgent"),
            "remove_note": ActionRule("remove_note", "notes", "NotesAgent"),
            "restore_notes": ActionRule("restore_notes", "notes", "NotesAgent"),
            "get_weather": ActionRule("get_weather", "browser_access", "WebInfoAgent"),
            "open_website": ActionRule("open_website", "browser_access", "WebInfoAgent"),
            "send_whatsapp": ActionRule("send_whatsapp", "messaging", "MessagingAgent"),
            "emergency_alert": ActionRule("emergency_alert", "messaging", "MessagingAgent"),
            "care_alert": ActionRule("care_alert", "messaging", "MessagingAgent"),
            "save_contact": ActionRule("save_contact", "contacts", "MessagingAgent"),
            "list_contacts": ActionRule("list_contacts", "contacts", "MessagingAgent"),
            "remove_contact": ActionRule("remove_contact", "contacts", "MessagingAgent"),
            "set_emergency_contacts": ActionRule("set_emergency_contacts", "contacts", "MessagingAgent"),
            "get_emergency_contacts": ActionRule("get_emergency_contacts", "contacts", "MessagingAgent"),
            "google_search": ActionRule("google_search", "browser_access", "WebInfoAgent"),
            "current_time": ActionRule("current_time", "local_info", "WebInfoAgent"),
            "check_scam": ActionRule("check_scam", "local_info", "ScamAgent"),
            "calculate": ActionRule("calculate", "local_info", "WebInfoAgent"),
        }

    def is_allowed(self, action: str) -> bool:
        return action in self._rules

    def get_rule(self, action: str) -> ActionRule:
        if action not in self._rules:
            raise ValueError(f"Action '{action}' is not allowlisted")
        return self._rules[action]

    def list_actions(self) -> list[dict]:
        return [
            {
                "action": rule.name,
                "capability": rule.capability,
                "agent": rule.agent,
                "destructive": rule.destructive,
            }
            for rule in self._rules.values()
        ]
