# Finish connecting AI-Verse to Claude Code or Codex

Use this file when setup is requested, including before hooks have approval. The normal OS setup chat loads extension instructions through the registry; it must not depend on an unapproved hook running first.

## First: which app does the member use?

Only give steps for the app the member is using right now. Never show Codex steps to a Claude Code member, or the other way round.

- **Claude Code:** the member runs `ai-verse-os connect` (or you run it for them if they agree). It installs the helpers, asks once about Claude's own memory, and prints one plain line saying whether the OS is connected and what is left. Then the member quits and reopens Claude Code in the OS folder, says yes if it asks to trust the folder, and starts a new chat. There is nothing to approve in a settings screen. Tell them before the restart what will happen, and check afterwards with `ai-verse-os connect` that it says "OS connected".
- **Codex:** follow the rest of this file.

Either way, tell the member plainly: anything they said before the helpers were on was not saved, so they should repeat anything important (a preference, a goal, a correction) in the new chat.

## Codex: explain the approval in plain English

Your AI-Verse helpers are installed. They load relevant notes when you send a message and let me save useful outcomes through your OS while working. These small programs can read and update local AI-Verse files, so Codex requires you to review them before allowing them to run.

No coding is needed:

1. Open Codex Settings. On Mac you can press ⌘ ,.
2. Select Hooks.
3. Find the six hooks for **[your AI-Verse project]**.
4. Review the items awaiting approval and choose the option to Trust them.
5. Return to the setup chat and say “Done.” The assistant will check the connection.

The labels are UserPromptSubmit (load context), SessionStart (restore context), PostToolUse (record limited evidence), Stop (finish checks), Interrupt (stop further writes), and SessionEnd (housekeeping).

If the screen differs, ask for a screenshot of Settings → Hooks and guide from the actual screen. Do not invent button labels. If the member skips approval, ordinary OS use can continue while automatic helpers remain unavailable. Do not nag on every message.

## Assistant checks after Done

Use the installed package's setup/doctor interface and the installation's admitted Python/runtime. Check actual discovery and trust, then genuine callbacks for the current build. Do not mark setup complete from the member's word or from file existence alone.

If trusted but not running, say: “The helpers are approved. Please start a new local chat in this same AI-Verse project and say ‘Check my AI-Verse setup.’ I will verify the connection there.” Preserve setup progress.

For recall verification, offer a harmless check whose actual tool result can be saved as setup history through Memory. In a separate fresh chat, retrieve and verify the exact canonical source. Do not fabricate lifecycle events, user preferences, history or owner receipts. Do not create/send to another chat without the member's authorization.

## Conversation behavior and updates

Automatic Stop follow-up messages are **off by default**. Review and useful writeback should happen in the original turn. A missed review is recorded for maintenance rather than forcing another message. There is no guarantee of an invisible review after every response.

An optional native scheduled review is a separate disclosed schedule. Explain its time, scope and how to disable it. Local reviews require the computer and app running. Keep notifications quiet unless there is a meaningful issue or a decision is needed.

If a member explicitly opts into Stop fallback, first explain: “Codex can add an automatic follow-up in this chat when a review is missed. It may look like a message from you, contains AI-Verse-generated instructions, and uses another Codex turn.” Never enable it silently.

After a code update, changed definitions may require trust again. Say: “AI-Verse updated its helpers. Open Settings → Hooks and review the changed items for this project, then say Done.” Do not edit trust records or use bypass flags in member setup.

## Installer integration

Distribution should verify the versioned package, invoke its install interface with the selected OS root and that project's admitted runtime metadata, then display this guidance and resume its existing setup flow. The package generates local paths; it ships no member state or trust. Public interface: install, setup, doctor, descriptor, remove. Package export is a maintainer action. The existing OS Distribution release must explicitly admit this component; the local package alone does not publish or change that release.

## Claude Code (second adapter)

The same learning bridge can also serve Claude Code in this project. It sits on top of the normal package installation, so run the usual `install` first. The Claude commands change only `.claude/settings.local.json` and one record file, `.aiverse/extensions/ai-verse-codex-learning/claude-adapter.json`. They never touch `.codex/`, the shared registry entry, the install receipt or `config.json`.

Use the same Python as the install. Replace the paths with this project's.

- Set up: `install.py claude-install --root ROOT --python PYTHON`. It adds the five Claude hooks, a few narrow permission rules (the bridge commands and one notes folder, `runtime/codex-learning/claude-input/`) and turns Claude's own automatic memory off for this project. Everything else already in the file stays.
- Check: `install.py claude-doctor --root ROOT --json`. Read only. It says whether the hooks, permissions and memory switch are in place, and whether the hooks match the installed bridge.
- Switch off for good: `install.py claude-remove --root ROOT`. If nobody else edited the settings file it is restored byte for byte. If it was edited, only our own entries are removed and anything you changed is left in place and listed.
- Pause without removing: `bridge.py set --enabled false` switches learning off for both apps.
- After an update: `install` refreshes the Claude hooks when they are already set up. If `claude-doctor` still says the build is old, run `claude-install` again.

Claude Code may ask you once to trust the folder. Claude blocks JSON typed into shell commands, so the assistant saves each review as a small note file in the notes folder and passes it with `--input-file`. The bridge deletes the note as soon as it has read it, whether the review is accepted or refused.
