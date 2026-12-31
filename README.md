# meshy-connectors

Builds the packages that connect a host to Meshy's hosted MCP server (`mcp.meshy.ai`, `mcp.meshy.cn`) from one source: WorkBuddy, MiniMax, OpenAI's plugin directory (ChatGPT and Codex) and Kimi. Each package is the server's connection settings (on MiniMax, the App that holds them), its skills, and the name, description, examples and icon a host shows. The skills are one hosted-MCP skill, or on OpenAI Meshy's two CLI skills, which use the hosted tools where a session lists them. It also builds Meshy 3D's Buddy app for WorkBuddy, an app with its own pages that works through the WorkBuddy connector ([The Buddy app](#the-buddy-app)).

Not built here: the CLI and its skills (meshy-3d-agent; this repo vendors the two skills from one of its tags), the local MCP server, and the Antigravity plugin, which keeps its own repo. The skills-only Codex package is retired: `openai-ai` carries both skills to ChatGPT and Codex.

## How a package is built

```
base/                    what a Meshy connector is: names, examples, MCP settings, the skill, the icon
  + layers/site/<site>   the server address and the key hosts file it under (ai, cn)
  + layers/host/<host>   what the host can do and the fields only it reads (workbuddy, buddy-app, minimax, openai, kimi)
  + layers/env/<env>     a test package's server (staging)
  + targets/<target>     identity, version, and the few fields only this package has
  → exporters/<platform> the platform's files, zipped into dist/<target>-<version>.zip
```

A target lists its layers, which apply in site, host, env order, one of each at most; the target file applies last.

- Objects merge key by key, arrays replace, and `null` deletes a key. Setting a key to the value it already has is an error.
- `{{ a.b }}` variables expand after the merge, in the config, in the skill text and in the Buddy app's pages. The skill's version is the package's, and its name is `{{ mcp.server_key }}-skill`, so `meshy` ships `meshy-skill` and `meshy-3d` ships `meshy-3d-skill` from one file.
- `mcp.server_key`, the key a host files the server under, is set once per site (and for staging, in `env/staging`), never in a target, so every package of one site names the same connector.
- Every layer is checked against `schema/connector.schema.json` for keys and types; the merged target is checked in full.
- Every change a layer makes to a value set before it is printed and kept in the build report.
- `cli_skills` ships skills vendored from another repo instead of the hosted-MCP skill: `vendor/meshy-3d-agent/` is one tag of meshy-3d-agent copied as it is (`scripts/sync_vendor.py`), of which `cli_skills.patches` changes exact passages and `cli_skills.omit` leaves files out. They take no variables; see [A new meshy-3d-agent release](#a-new-meshy-3d-agent-release).
- Exporters only map fields to a platform's files and names; they decide no content.

## Targets

| Target | Layers | Server | Version | Published |
|---|---|---|---|---|
| `workbuddy-ai` | site/ai, host/workbuddy | `mcp.meshy.ai` | 0.1.8 | yes |
| `workbuddy-cn` | site/cn, host/workbuddy | `mcp.meshy.cn` | 0.1.8 | yes |
| `workbuddy-ai-staging` | site/ai, host/workbuddy, env/staging | `mcp.staging.meshy.ai` | 0.1.7 | no, test only |
| `minimax-ai` | site/ai, host/minimax | `mcp.meshy.ai` | 0.1.7 | no, waiting for MiniMax |
| `openai-ai` | site/ai, host/openai | `mcp.meshy.ai` | 1.4.1 | yes |
| `kimi-cn` | site/cn, host/kimi | `mcp.meshy.cn` | 0.1.5 | no, in testing |
| `kimi-ai` | site/ai, host/kimi | `mcp.meshy.ai` | 0.1.5 | no, in testing |
| `buddy-app-cn` | site/cn, host/buddy-app | through the `meshy-3d` connector | 2.0.0 | no, to be uploaded to WorkBuddy's open platform |

At 0.1.1, `workbuddy-ai` and `workbuddy-cn` rendered file for file the hand-made 0.1.1 packages they replaced; since 0.1.2 every package takes `workbuddy-cn`'s description from base, under its own name; since 0.1.3 (0.1.2 for the unpublished two) the skill also names the hosted MCP's tools added since 0.1.1, and names the server's own tool definitions and instructions as what the tools follow. Since 0.1.4 (0.1.3 for the unpublished two) the skill says `show_model` and `open_meshy_studio` are there only on a host that shows cards, and how a result is told without them, it chooses models by the use, asking for the use and never for a model, as the server's instructions do, and it says to reconnect Meshy in the connector or plugin. Since 0.1.5 (0.1.4 for the unpublished two, 0.1.2 for `kimi-ai`, 0.1.1 for `kimi-cn`) it says that remeshing and rigging take models made on the Meshy website, and names `rig_model`'s `include_fingers`. Since 0.1.6 (0.1.5 for the unpublished two, 0.1.3 for `kimi-ai`, 0.1.2 for `kimi-cn`) it says that how many downloads are left, and whether the plan can download a model at all, come from `get_task` for that model, not from `get_balance`. Since 0.1.7 (0.1.6 for the unpublished two, 0.1.4 for both Kimi packages) its description says when to use it and when not, and its version is the package's own. It names `resize_model`, `get_account`, `video_to_motion`, `rig_model`'s `skeleton_template` and the creates' `auto_size`. It has the agent say the models and the credits before a create, say before one that a plan may show a model without letting it be downloaded, give a rig a height, put several actions in one `animate_model` call, take a face budget to a low-poly model with `target_polycount`, and leave `pose_mode` out for a four-legged animal. It says which models `remesh_model`, `texture_model` and `resize_model` refuse, and that the tools do not check or prepare a print. Since 0.1.8 (0.1.7 for the unpublished two, 0.1.5 for both Kimi packages) it says how to prepare a print where the host lists the tools for it: check the plain model for free, repair it only on an `error` or `unknown` verdict and check again, then texture a color print, size the model and separate its colors. Where the host does not list them it says, as before, that this cannot be done here; splitting a model and unwrapping UVs never can. It also prices a job of several steps with `plan_job`, where the host lists it. There is no China staging package: meshy.cn has no staging server, and its network cannot reach `*.meshy.ai`.

`openai-ai` is Meshy 3D in OpenAI's plugin directory, for ChatGPT and Codex: the hosted MCP server and the skills `meshy-3d-generation` and `meshy-3d-printing`. Their text is meshy-3d-agent's, with the small changes `cli_skills.patches` lists: they send work to the hosted tools first and to the Meshy CLI for what the tools do not do (UV unwrapping, model files from outside Meshy, splitting a model and preparing it for the printer). The package installs the CLI by exact version, since the directory's skill check reports an install by version range as code from a mutable source. Its 1.2.0 is the hand-built 1.2.0 package it replaces, file for file, except for review fixes to both `SKILL.md` files and `references/tools.md`. Its 1.2.1 corrects that routing: a CLI step that needs the file of a model the hosted tools made takes it from `download_model`, since `meshy download` finds no file on such a task; a task neither the host nor the CLI can find is not called expired; a print session where the CLI cannot be set up continues on the hosted tools only when they are listed, and the print skill's CLI rules are scoped to CLI steps; the download recipe quotes its path. Its `LICENSE` names Meshy LLC, the package's author, as the copyright holder, where 1.2.0's said Meshy. Its 1.2.2 gives a rig a height and puts several actions in one `animate_model` call, names `video_to_motion`, says which models `remesh_model`, `resize_model` and `texture_model` refuse and how to go on, and limits the three days a task is kept to tasks made on the CLI. It leaves out the DeepSeek Harness reference (`cli_skills.omit`) and every plan to buy or pricing link: the exporter refuses a package whose text holds `/pricing`, `/settings/subscription` or "paid plan". It also says that the CLI does not take a model made on the Meshy website by its ID, and to give the step its saved file instead. Its 1.3.0 takes the skills from meshy-3d-agent 1.2.1, whose own `SKILL.md` and `references/tools.md` replace the ones this repo wrote until then, and installs CLI 1.2.0. Its 1.4.0 takes meshy-3d-agent 1.3.0, whose text replaces most of the patches: a session with no terminal checks, repairs and colors a print with the hosted tools. Its listing and its review cases say so too. Upload the zip as a new version of the existing plugin; publishing the approved version replaces the live one. Reviewer credentials go into the portal, never into the package.

`minimax-ai` is the US region's MiniMax Plugin. It holds no server address: MiniMax allows no OAuth in a plugin's `*.mcp.json`, so MiniMax's Connector connects to `mcp.meshy.ai` and signs users in, and the package's `meshy.app.json` names that App by its provider. MiniMax confirms the provider only after it has connected and tested the server (MiniMax's App (MCP Server) Integration Guide); until then `host.minimax.provider` holds the one Meshy proposes, and the package is not submitted. Submit the zip on MiniMax's form with the US region and the `name` from `plugin.json` (MiniMax's Plugin Development and Submission Guide, §9).

`kimi-cn` and `kimi-ai` are Kimi's plugins: `kimi.plugin.json`, the locale files and the hosted-MCP skill, in Kimi's plugin manifest format (statics.kimi.ai/catalog/schemas/kimi.plugin.schema.json). Kimi lists plugins by region: `kimi-cn` (`meshy-3d`) connects to `mcp.meshy.cn` for Kimi in China, `kimi-ai` (`meshy`) to `mcp.meshy.ai` for Kimi elsewhere, both shown as "Meshy 3D"; their names differ, so one Kimi account can install both. The two carry the same texts in both languages. `kimi-cn`'s default language is Chinese and `kimi-ai`'s English; otherwise they differ in their name, server, website and icon address alone. Both ship `locales/zh-CN.json`, `kimi-cn` too although Chinese is its default: without that file Kimi's Chinese interface showed the detail text for the tagline and the skill's frontmatter for its name and description (Kimi Work, 2026-12-25). Kimi signs users in to the server by OAuth. Kimi takes the icon as a public URL, not a file: each package names its site's own app icon. Kimi shows no model cards. To test and submit it, give Kimi Work's Plugin Builder (type `/` in a chat) the package, install it from Plugins → Personal, and once it works, choose "申请发布到官方市场" from the ✉️ button on its page (Kimi's help, "Plugins and skills → Publish"). Kimi's catalog has a 3D tab, but the manifest's documented categories have no 3D value, so the package sets none and leaves the tab to Kimi's review.

## The Buddy app

`buddy-app-cn` is a third kind of package, beside the connector packages and the plugins: Meshy 3D's Buddy app in WorkBuddy (Buddy App 2.0). A WorkBuddy connector package (`workbuddy-*`) is the server's connection settings and the hosted-MCP skill, which WorkBuddy lists as a connector. The Buddy app holds neither. It is an app with one tab, the studio page, whose shell checks that the user has connected the Meshy connector and frames the studio UI, and with Meshy's scene capsules and template prompts, which WorkBuddy offers in the chat beside the studio while that chat is empty. That chat shows the scenes of one work mode, the default, with no way to pick another, so all twenty are in one mode, `meshy`. Models are made in that chat, the one place the app takes a request: the shell gives the studio UI each tool result as Meshy's server sent it, and the server has the studio show no Home and no composer of its own in WorkBuddy. It reaches Meshy through that connector, which it names by its id: `mcp.server_key`, the key `workbuddy-cn` files the server under. Both take it from `layers/site/cn.yaml`, so they cannot drift apart, and a test holds the app's connector to `workbuddy-cn`'s.

- `base/buddy-app/` holds the app's files: `locales/` every text but the description, `prompts/` what the chat adds to the agent's instructions (`meshy.txt`, the mode's, for every message: what all scenes share, and each group's key rules in short for a message sent with no scene; `<group>.txt` for a scene of that group, `game`, `print` or `product`, the 1.0 app's modes; WorkBuddy puts the mode's first, then the scene's, and keeps the first 16,000 characters of the two, a limit the build holds them to), `assets/` the capsule icons (the app's icon is base's, and the mode's too), and `shell/`, the studio page. `layers/host/buddy-app.yaml` holds the app's description, its scenes in the order the chat shows them (`host.buddy_app.conversation`) and the page bridge's methods it calls; `targets/buddy-app-cn.yaml` the studio UI build it frames (`host.buddy_app.studio_url`, one content-hashed `app.js` on `cdn.meshy.cn`) and the origins its pages may reach. A new studio UI is a new address there and a new package version.
- The shell is plain ES modules with JSDoc types, shipped as written: no compile or bundle step. Variables expand in its files alone, which gives it the connector id and the studio UI's address. `bridge.js` holds types only; no page loads it. Its tests run on Node.
- The exporter refuses a text, icon or prompt that the mode and its scenes name and `base/buddy-app/` lacks, and one it holds that nothing names.
- WorkBuddy's own app toolkit packed a first build of 2.0.0 of this app before it moved here. `buddy-app-cn` renders that package file for file (`buddy-app.json`, `extension.json`, `distribution.request.json`, the three text files, the icons, two of the three prompts and `index.html`), but for the studio page's code: there `main.js` is one minified bundle, here it is the shell's modules as written (`main.js`, `answered.js`, `connection.js`, `studio-host.js` and `bridge.js`), and the comments in `app.html` and `shell.css` no longer name files outside this repo. Since then, before 2.0.0 was released, `app.html` has moved to a newer studio UI build, `prompts/game.txt` tells humanoid characters from four-legged ones for rigging and animation, the shell finds Meshy's server by this site's connector before it looks for the studio's tool, so that a user who has connected both Meshy sites gets the account the page checked, and the app has left its chat home (the 对话 tab) for the chat beside the studio: its scenes are that chat's, in one mode (`conversation.modes`), with the rules the three prompts share moved to `prompts/meshy.txt` and the mode icons gone, the studio tab is named 工作室 (Studio), and the shell no longer puts back the studio's Home and composer, which the server leaves out in WorkBuddy, nor makes the studio's frame 150px taller than the tab to hide the strip a full-screen studio keeps free for a composer. As that toolkit does, the exporter loads WorkBuddy's page bridge (`https://www.workbuddy.cn/wb.js`) first in every page and adds its origin to `scriptDomains`. WorkBuddy's own package validator finds no error in either package; this one lacks the toolkit's warning that the chat home shows no prompts before a capsule is chosen. The zip also lists its folders, which the toolkit's does not.
- The package carries the app's own id, `meshy-3d`. The open platform's ID for the app is bound by WorkBuddy's publish skill when the app is uploaded, and the repo never holds it. To change and release the app, follow `.claude/skills/release-buddy-app/SKILL.md`.
- Only the China site has a Buddy app. An international one would be a second target, `buddy-app-ai` (site/ai, host/buddy-app), with its own studio UI address and origins. `host.buddy_app.language` picks only the default text file (`extension.nls.json`). An English-first target also needs the Chinese written into the shell changed by hand, in `base/buddy-app/shell/`: in `main.js`, the language it falls back to when WorkBuddy names none (`zh-CN`); in `index.html`, `lang="zh-CN"` and the title `Meshy 工作室`; in `app.html`, `lang="zh-CN"` and `meshy-locale` `zh`. Nothing in the config sets them, so a second language means a second shell, or these taken into the config first.

## Usage

Python 3.11 or later; Node 22.7 or later for the Buddy app's shell tests, which import the shell's `.js` files as ES modules with no `package.json`: Node takes them for modules by their syntax by default since 22.7.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build.py                    # every target into dist/
.venv/bin/python build.py workbuddy-cn       # one target
.venv/bin/python build.py --check            # rendered files against snapshots/, writes nothing
.venv/bin/python build.py --write-snapshots  # after a change, then commit snapshots/
.venv/bin/python -m unittest discover -s tests
.venv/bin/python scripts/sync_vendor.py --check  # vendor/ against its pinned tag, over the network
node --test "tests/buddy-app/*.test.js"          # the Buddy app's shell
```

The tests, the shell's tests and the two `--check` commands also run on every pull request and on every push to `main` (`.github/workflows/check.yml`).

`dist/` (not committed) holds the zips, `SHA256SUMS` and `build-report.json`: the source commit, and per target its layers, version, zip digest, every file's digest and the overrides. The same tree zips to the same bytes.

## Changing a package

1. Edit `base/` to change every package, a layer to change the packages that use it, or a target to change one.
2. Bump `version` in every target whose files change.
3. Run `build.py --write-snapshots` and commit `snapshots/` with the change, so the PR shows exactly what each package will contain.
4. After the merge, build from `main`. The holder of the platform account uploads the zip from `dist/`; paste the build report into the ticket. The Buddy app has its own steps: `.claude/skills/release-buddy-app/SKILL.md`.

Once a target is `published: true`, its `id`, `mcp.server_key` and skill names stay as they are: hosts file installs and sign-ins under them.

### A new meshy-3d-agent release

1. `scripts/sync_vendor.py --tag vX.Y.Z` rewrites `vendor/meshy-3d-agent/` and pins the tag. Never edit `vendor/` by hand: the build checks every file against `vendor/meshy-3d-agent.json`.
2. Run `build.py openai-ai`. It stops at every patch in `cli_skills.patches` (`layers/host/openai.yaml`) whose passage the release changed. Drop the patch when the release now says the same, else write its `old` again from the new text.
3. Read `git diff vendor/` for what the build cannot judge: new text for one other host, which goes into `cli_skills.omit` with a patch for what points at it, and a patch that still matches but says what the release now says elsewhere.
4. For a new CLI version, change it everywhere in `cli_skills.patches` (`meshy-cli@X.Y.Z` and `install X.Y.Z`), and in `tests/test_cli_skills.py`, which holds the package to one version.
5. When the hosted tools change, take `base/hosted-tools/mcp.meshy.ai.json` again from the server's `tools/list`: the build checks every lower-case snake_case word outside fenced code, in backticks or not, in each `references/tools.md`, in each `SKILL.md`'s *How to run it* and in `base/skill/SKILL.md` against that list and the `other_words` beside it. It does not see a one-word name (`purpose`), nor whether a parameter belongs to the tool it is named with.
6. Bump `version` and write `release_notes` in `targets/openai-ai.yaml`, then write the snapshots and open the PR as above.

## Not here yet

- More CI: the hosted tool list against each site's `tools/list`, frozen identities, version bumps, no internal hosts in public packages.
- One hosted-MCP skill merged from today's WorkBuddy, GPT and Kimi texts. `base/skill/SKILL.md` is WorkBuddy's 0.1.1 skill plus the tools added since; the OpenAI package's is meshy-3d-agent's `references/tools.md`.
- `minimax-cn`, the China region's MiniMax package.
- The submodule in meshy-integrations.
