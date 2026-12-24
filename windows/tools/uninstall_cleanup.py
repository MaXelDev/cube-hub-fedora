"""Run by the uninstaller: takes Claude Code's hooks out (settings.json is copied first) and the
Telegram secrets out of Windows' credential manager."""
from cubehub import claude_hooks, telegram

try:
    hooks = claude_hooks.ClaudeHooks()
    if hooks.state in (claude_hooks.CONNECTED, claude_hooks.PARTIAL):
        hooks.disconnect()
finally:
    telegram.keyring_delete("bot-token")
    telegram.keyring_delete("unlock-secret")
