# Changelog

## Unreleased
- Bot TV: a link to a video plays its picture as well as its sound (`media.video`, on by default), and `!watch`
  (`!tv`) plays anything as video. `media.max_video_height` (720) caps the quality. Videos play from the start at
  their own volume; the visualizer steps aside while one plays.
- Music is now **Media** (`modules.media`, the `media:` settings, `pip install "vectiq[media]"`). Rename `music:`
  to `media:` and `modules.music` to `modules.media` in config.yaml; the `music` extra is gone (`media` has yt-dlp).
- Media visualizer: an optional MilkDrop-style light show as the bot's video while music plays (vector-milkdrop).
  Off by default (`media.visualizer`); `!visualizer on|off|next|previous|list|<look>`, 🌈 and 🎨 buttons on the Now
  playing card, which shows the look.
- Dashboard access by role: a community's owner (or a bot owner) chooses, per Vector role and for community admins,
  what they can see and change: Everything, Moderator, Helper, Look only, Nothing, or area by area (Overview, Members,
  Moderation, Tickets, Channels & roles, Role menus, Onboarding, Leveling, Economy, Giveaways, Games, Security cam,
  Announce, Module pages, Audit log). Enforced on every request and live; people with a role that has access can sign
  in; the menu only shows what they may open, and look-only pages say so.
- JSON modules: a whole module in one `.module.json` file (commands, autoresponders, timers, settings, and
  optional Python). A forgiving checker (broken parts are skipped with a note), a template and a prompt for asking an
  AI to write one. Added modules live in `data/json-modules/`, appear with every other module, switch on and off live,
  and have their settings on the dashboard. Code is only accepted with `marketplace.allow_code` and starts off.
- Marketplace: a new dashboard page to browse a GitHub marketplace (default lucky-edgelord/aio-marketplace), add,
  update, export and remove modules, and add a module from a file or pasted JSON, checked as you type. Files are read
  from raw.githubusercontent.com only and checked against the catalog's SHA-256. Chat: `!module market|get|remove`.
  CLI: `vectiq --check-module|--import-module|--export-module`. MCP: tools to write, check, add and remove modules.
- Folder plugins can be exported as JSON modules with their code.
- Fixed: configs no longer share nested default settings, so changing one can't change another.
- Fixed: a test that could hang for 90 seconds while the bot shut down.
- Channels & roles in the dashboard: create, edit, move and delete channels (text, voice, forum) and categories;
  per-channel and per-category permissions (allow / inherit / deny) for @everyone, roles and members; create,
  edit, reorder and delete roles; what @everyone may do.
- MCP server (FastMCP): a module that lets Claude or any MCP client manage communities (structure, roles,
  permissions, members, moderation, messages, modules, settings) over streamable HTTP with a bearer token, plus
  `vectiq --mcp` for stdio apps like Claude Desktop. `mcp.read_only`, audit log entries as `mcp`.
- vectiq.manage: one shared layer for community management, used by the dashboard and MCP.
- Automod is now Sentire (by JSKitty). The built-in automod module is gone: old configs and saved dashboard
  settings that switched it on switch Sentire on, and banned words carry over. Two modules do the job, one at a
  time: `sentire` runs your own copy; `sentire_official` invites the official Sentire-001
  (npub1pc5sdve5w6wczjhhnzu4te7ayjujlprm2y4ndx044gzsqx0gq64qytz06y) and manages its role (delete/kick/ban).
- Saved dashboard settings for modules that no longer exist are skipped one by one instead of all being ignored.
- Sentire module: builds (`vectiq --install-sentire`) or finds the Sentire moderation bot, writes its
  sentinel.toml from Vectiq's `sentire:` settings (dashboard and wizard too), runs and supervises it with its own
  identity, invites it into communities with a role (`!sentire invite`), and shows status and log (`!sentire`,
  dashboard page). It does automod's job, so it swaps with Automod.
- Module dashboard pages: any module, built-in or plugin, can add a page to the dashboard by returning data
  (status tiles, text, lists, tables, a live log, buttons) from `dashboard_panel`; no JavaScript needed.
- Plugin modules: modules can come from a `modules/` folder or from pip packages (entry point group
  `vectiq.modules`), with their own commands, settings (dashboard and wizard) and config section. A module fills a
  job (`provides`): a plugin can replace a built-in, and switching one on swaps the other off, live. New:
  `!module info|reload|scan|install|uninstall`, `vectiq --modules|--install-module|--uninstall-module|--new-module`,
  `vectiq.plugin` (the stable plugin API), `plugins.dirs` and `plugins.allow_install`. Example plugin:
  `examples/vectiq-ai-automod` (an LLM automod for any OpenAI-compatible API, local Ollama by default).
- Everything is a module: one registry of every feature, grouped (Safety, Members, Community, Fun, Integrations).
  Only modules that are on are imported. Switching one on or off applies live, with no restart, from `!module on|off`,
  `!modules`, the dashboard, both setup wizards, settings import, rollback or `!vectiq reload`. A module whose
  optional package is missing stays off and says what to install. New pip extras: `music`, `nudenet`,
  `nsfw-detector`, `all`.
- Automod is its own module with a switch per rule: mentions, caps, words, invites (Vector, Discord, Telegram,
  WhatsApp, Signal, Matrix), links, floods, duplicates, risky files, zalgo; actions delete, warn, timeout or log;
  exempt roles and channels. Old `moderation.automod` settings are upgraded automatically.
- Link safety: links checked against oisd.nl blocklists (big by default, NSFW optional, any domain list), cached
  and refreshed, with allow/block lists and optional Google Safe Browsing. `!linksafety check|update`.
- Image guard: a per-community blocklist of pictures matched by perceptual hash (`!imageguard block|unblock|list|test`)
  and optional nudity detection with NudeNet, nsfw-detector, Sightengine or your own HTTP API, loaded lazily.
- Stream & video alerts: YouTube uploads (no key), Twitch go-lives (Helix) and RSS/Atom feeds, from config.yaml or
  `!notify add|remove|check`, remembering what was already posted.
- Music: voice playback through yt-dlp and a streaming ffmpeg source; play (search, links, playlists), search,
  playnext, queue, nowplaying, skip with vote-skip, forceskip, skipto, back, replay, seek, pause/resume, loop,
  shuffle, move, remove, clearqueue, removedupes, leavecleanup, volume, filters, 24/7, a DJ role and auto-leave.
  Mini games moved from `!play <game>` to `!game <name>` (it also guesses typos), so `!play` is music only.
- Docker image: ffmpeg included and an `EXTRAS` build argument.
- Installers for every system: `install.sh` now also supports Linux (apt, dnf, pacman, zypper, apk; systemd user service), `install.ps1` for Windows (winget, scheduled task), with matching `uninstall` and `run.ps1` scripts.
- pip install: `pipx install "vectiq[dashboard,webhooks] @ git+https://github.com/lucky-edgelord/aio-vector-bot"`, `vectiq --init` (writes config.yaml and .env), `vectiq --version`, the example files bundled in the package, and `--setup` creating a missing config.yaml.
- Docker: a `Dockerfile` and `docker-compose.yml` (settings in `docker-config/`, data in `docker-data/`), a CI image build, `VECTIQ_DASHBOARD_HOST`, and a Docker guide.
- Verification, with ideas from GateBot (henk.tech, MIT): a `captcha` mode with a personal one-time link and a
  CAPTCHA page (Turnstile, hCaptcha or reCAPTCHA); lasting verification records with the role restored on rejoin
  or the next message; one verification per device (keyed hashes of IP, cookie and browser, expiring after
  `device_check_days`) with `on_duplicate: refuse | kick | softban`; `min_age` and an `adult_role` claimed with
  `!adult`; an invite-gate lobby (`invite_to`); `gate: channel | all` hides messages until people verify, with a
  `spam_kick` limit; `!unverify`, `!verification` (setup and permission check), `!verification reset`.
- Softbans: `!softban` takes roles and kicks, kicks again on sight, and becomes a ban after `softban_escalate`
  returns; `!unban` lifts softbans too.
- Channel settings match names loosely everywhere ("mod-log" finds "🛡┊mod-log"). New channels:
  `verification.log_channel`, `tickets.log_channel`, `welcome.leave_channel`, `onboarding.log_channel`.
  `!communityinfo` shows the community id.
- Setup wizard, installer-style and conversational, on the dashboard and in the terminal (`vectiq --setup`, which
  edits `config.yaml` in place and keeps every comment). The installer offers to run it.
- Settings export and import as YAML with a preview of every change: dashboard Settings, `--export-config`,
  `--import-config`.
- Restore points, like System Restore: daily, before imports, the wizard, database upgrades and rollbacks, and
  by hand with a description. Roll back live from the dashboard, `!restorepoint` or `vectiq --restore`; every
  rollback can be undone. The bot's key is never included.
- Documentation site on GitHub Pages: guides for every feature, a command reference and a settings reference built
  from the code and `config.yaml`, search, and a link checker (`python tools/build_docs.py`). Every setting in
  `config.yaml` now has a comment.
- Event calendar: `!event create Title | friday 8pm | 2h | details` (natural times in the community's time zone),
  posts in the announcements channel with a drawn banner or an attached picture between the text and footer,
  RSVP by reaction (going / maybe / can't go) with capacity and waitlist, repeats (daily, weekly, biweekly,
  monthly), general reminders in the channel and personal reminders by DM, optional attendee roles, `!calendar`
  month picture, `.ics` export, edit/cancel/repost, and an Events section in dashboard Settings.
- Security cam (off by default): echoes every message from every channel into one staff channel with the
  author, channel, time, text and attachments. `!securitycam set/off`, a dashboard page and a Settings section.
- Web dashboard (FastAPI, off by default): username/password logins tied to Vector npubs, optional sign-in by
  Vector DM code, members and moderation, leveling, economy, tickets, role menus, giveaways, games, onboarding,
  announcements, audit log, settings layered over config.yaml, webhooks and user management.
- `vectiq --add-user/--set-password/--delete-user/--list-users` for dashboard logins.
- Cog logic the dashboard reuses moved into plain methods (moderation `record`/`escalate`, giveaways `launch`,
  role menus `build_menu`, games `post_game`, webhooks `rotate_url`/`status`).
- Fonts are now included in non-editable installs.

## 0.1.0
- First release: moderation, leveling (image cards), economy and shop, tickets, verification, onboarding, reaction roles,
  giveaways, welcome, analytics, WebXDC mini games (Tic-Tac-Toe, Connect Four, Trivia, Slots), YAML-declared webhooks.
- Tickets close with a 🔒 reaction (configurable `tickets.close_emoji`) and work on communities still on the legacy
  roster (private channel plus per-member access instead of overwrites).
- SQLite storage with versioned migrations; typed, validated `config.yaml`.
