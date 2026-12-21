---
description: Start an ongoing voice conversation
argument-hint: "[voice] [message]"
---

# /voicemode:converse

Start an ongoing voice conversation with the user using the `voicemode:converse` MCP tool.

## Implementation

Call the `voicemode:converse` MCP tool. Argument handling:

- `$1` — optional voice name (e.g. `af_river`, `samantha`, `nova`). If non-empty, pass it as the `voice` parameter to the tool. If empty, omit `voice` so the tool uses its default.
- `$2` — optional initial message. If non-empty, use it as the message to speak. If empty, open with ONE short line of a few words (for example "Listening." or "Go ahead."): no greeting speech, no recap, no list of what you can do. The user started this call to talk, so get out of the way.

All other parameters have sensible defaults.

### Examples

- `/voicemode:converse` — no args, default voice, a few-word opener
- `/voicemode:converse af_river` — use voice `af_river`, a few-word opener
- `/voicemode:converse af_river "let's plan the day"` — use voice `af_river`, open with the given message

If `$1` is provided but doesn't look like a known voice name (e.g. it contains spaces or punctuation that voices don't have), assume the user meant it as a message and pass it as the message instead — don't fail silently on a typo.

## If MCP Connection Fails

If the MCP server isn't connected or the tool isn't available:

1. **Run the install command:**
   ```
   /voicemode:install
   ```
   This installs VoiceMode CLI, FFmpeg, and local voice services.

2. **Or install manually via CLI:**
   ```bash
   uvx voice-mode-install --yes
   voicemode whisper service install
   voicemode kokoro install
   ```

3. **Check service status:**
   ```bash
   voicemode whisper service status
   voicemode kokoro status
   ```

4. **Reconnect MCP server after install:**
   Run `/mcp`, select voicemode, click "Reconnect" (or restart Claude Code)

For complete documentation, load the `voicemode` skill.
