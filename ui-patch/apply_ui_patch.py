"""Add (or remove) the richtext add-on in every installed copy of Strata's chat page.

    python apply_ui_patch.py          add it (safe to run again; run after every `strata update`)
    python apply_ui_patch.py --undo   put the page back exactly as Strata shipped it
    python apply_ui_patch.py --status show which copies have it

Strata serves its page files straight from disk with no caching, so a browser refresh picks the change up; no restart.
"""
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import deployment
FILES = ("richtext.js", "richtext-live.js", "richtext-charts.js", "richtext-shell.js", "richtext-terminal.js", "richtext-code.js", "richtext-sidebar.js", "richtext-frontier.js", "richtext-lessons.js", "richtext-turbo.js", "richtext-files.js", "richtext-factcheck.js", "richtext-integrations.js", "richtext-sync.js", "richtext-remote.js", "richtext-mobile.js", "richtext-notify.js", "richtext-appearance.js", "richtext-header.js", "richtext-chatsettings.js", "richtext-computer.js", "richtext-brief.js", "richtext-learned.js", "richtext-replies.js", "richtext-plan.js", "richtext-analytics.js", "richtext-autoapprove.js", "richtext-folder.js", "richtext-composer.js", "richtext-context.js", "richtext-brand.js", "richtext-themes.js", "richtext-fonts.css", "richtext-monitor.css", "richtext.css", "vendor/rt-echarts.min.js", "vendor/rt-hljs.min.js", "vendor/rt-mermaid.min.js")
BACKUP = "index.html.pre-richtext"
CSS_TAG = '<link rel="stylesheet" href="web/richtext.css">'
JS_TAG = '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>\n<script src="web/richtext-analytics.js"></script>\n<script src="web/richtext-autoapprove.js"></script>\n<script src="web/richtext-folder.js"></script>\n<script src="web/richtext-composer.js"></script>\n<script src="web/richtext-context.js"></script>\n<script src="web/richtext-brand.js"></script>\n<script src="web/richtext-themes.js"></script>'
OLD_TAGS = ['<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>\n<script src="web/richtext-analytics.js"></script>\n<script src="web/richtext-autoapprove.js"></script>\n<script src="web/richtext-folder.js"></script>\n<script src="web/richtext-composer.js"></script>\n<script src="web/richtext-context.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>\n<script src="web/richtext-analytics.js"></script>\n<script src="web/richtext-autoapprove.js"></script>\n<script src="web/richtext-folder.js"></script>\n<script src="web/richtext-composer.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>\n<script src="web/richtext-analytics.js"></script>\n<script src="web/richtext-autoapprove.js"></script>\n<script src="web/richtext-folder.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>\n<script src="web/richtext-analytics.js"></script>\n<script src="web/richtext-autoapprove.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>\n<script src="web/richtext-analytics.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-live.js"></script>', '<script src="web/richtext.js"></script>']


OLD_TAGS.insert(0, JS_TAG)
FILES += ("richtext-chapters.js",)
JS_TAG = JS_TAG.replace('<script src="web/richtext-live.js"></script>',
                        '<script src="web/richtext-chapters.js"></script>\n<script src="web/richtext-live.js"></script>')

BUILD_FILE = "richtext-build.js"
OLD_TAGS.insert(0, JS_TAG)
JS_TAG = f'<script src="web/{BUILD_FILE}"></script>\n' + JS_TAG

# richtext-sync.js must run before Strata's chat list (chats-ui.js) reads the chats: it goes right after chatstore.js
EARLY_ANCHOR = '<script src="web/chatstore.js"></script>'
EARLY_TAG = '<script src="web/richtext-sync.js"></script>'


def with_early(html):
    if EARLY_TAG in html or EARLY_ANCHOR not in html:
        return html
    return html.replace(EARLY_ANCHOR, EARLY_ANCHOR + "\n" + EARLY_TAG, 1)


FONTS = tuple("fonts/" + f.name for f in sorted((HERE / "fonts").glob("*.woff2"))) if (HERE / "fonts").is_dir() else ()


def build_metadata():
    ui_files = [Path(__file__).resolve(), *(HERE / name for name in FILES + FONTS)]
    return {"ui": deployment.revision(HERE, ui_files), "host": deployment.host_revision(HERE.parent)}


def build_script(metadata):
    return f"window.StrataLoadedBuild = {json.dumps(metadata, sort_keys=True)};\n"


def dest(web, f):
    """Where an add-on file goes in Strata's web folder: fonts in web/fonts (Strata serves them at /fonts/), the rest flat."""
    return web / f if f.startswith("fonts/") else web / Path(f).name


MONITOR_ANCHOR = '<link rel="stylesheet" href="/web/tokens.css">'
MONITOR_TAG = '<link rel="stylesheet" href="/web/richtext-monitor.css">'


def patch_monitor(web):
    """Strata's API monitor page gets Alter's fonts (one stylesheet tag after its tokens)."""
    m = web / "monitor.html"
    if not m.is_file():
        return
    html = m.read_text(encoding="utf-8")
    if MONITOR_TAG in html or MONITOR_ANCHOR not in html:
        return
    if not (web / "monitor.html.pre-richtext").exists():
        shutil.copy2(m, web / "monitor.html.pre-richtext")
    m.write_text(html.replace(MONITOR_ANCHOR, MONITOR_ANCHOR + "\n" + MONITOR_TAG, 1), encoding="utf-8", newline="")


def web_dirs():
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Strata" / "components" / "control"]
    found = []
    for r in roots:
        if r.is_dir():
            found += [d / "serve" / "web" for d in sorted(r.iterdir()) if (d / "serve" / "web" / "index.html").is_file()]
    return found


def apply(web: Path, metadata=None) -> str:
    index = web / "index.html"
    html = index.read_text(encoding="utf-8")
    stamp = build_script(metadata if metadata is not None else build_metadata())
    if not (web / BACKUP).exists():
        shutil.copy2(index, web / BACKUP)
    for f in FILES + FONTS:
        d = dest(web, f)
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / f, d)
    (web / BUILD_FILE).write_text(stamp, encoding="utf-8", newline="")
    patch_monitor(web)
    early = with_early(html)
    if early != html:
        html = early
        index.write_text(html, encoding="utf-8", newline="")
    # already patched and in the current shape: nothing to do
    if JS_TAG in html:
        return "updated files"
    # a previous run may have left the block in a different shape (e.g. a duplicated script tag):
    # put the whole add-on block back exactly as JS_TAG lays it out, wherever the old one sits
    for stale in OLD_TAGS:
        if stale in html:
            html = html.replace(stale, JS_TAG, 1)
            index.write_text(html, encoding="utf-8", newline="")
            return "repaired"
    css_anchor = '<link rel="stylesheet" href="web/app.css">'
    js_anchor = '<script src="web/app.js"></script>'
    if css_anchor not in html or js_anchor not in html:
        return "SKIPPED: page layout changed, anchors not found"
    html = html.replace(css_anchor, css_anchor + "\n" + CSS_TAG, 1).replace(js_anchor, js_anchor + "\n" + JS_TAG, 1)
    index.write_text(html, encoding="utf-8", newline="")
    return "added"


def undo(web: Path) -> str:
    b = web / BACKUP
    if b.exists():
        shutil.copy2(b, web / "index.html")
        b.unlink()
    else:
        index = web / "index.html"
        html = index.read_text(encoding="utf-8")
        index.write_text(html.replace("\n" + CSS_TAG, "").replace("\n" + JS_TAG, "").replace("\n" + EARLY_TAG, ""), encoding="utf-8", newline="")
    for f in FILES + FONTS + (BUILD_FILE,):
        dest(web, f).unlink(missing_ok=True)
    mb = web / "monitor.html.pre-richtext"
    if mb.exists():
        shutil.copy2(mb, web / "monitor.html")
        mb.unlink()
    return "removed"


def main():
    dirs = web_dirs()
    if not dirs:
        print("No Strata control folders found under %LOCALAPPDATA%\\Strata\\components\\control")
        return 1
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    metadata = build_metadata() if mode not in ("--undo", "--status") else None
    for web in dirs:
        ver = web.parent.parent.name
        if mode == "--undo":
            print(f"{ver}: {undo(web)}")
        elif mode == "--status":
            on = JS_TAG in (web / "index.html").read_text(encoding="utf-8")
            print(f"{ver}: {'patched' if on else 'stock'}")
        else:
            print(f"{ver}: {apply(web, metadata)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
