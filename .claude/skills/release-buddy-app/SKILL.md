---
name: release-buddy-app
description: Change and release Meshy 3D's Buddy app for WorkBuddy (target buddy-app-cn). Use when moving the app to a new studio UI build, changing its texts, scenes, prompts, icons or shell pages, bumping its version, building its package, or putting a new version on WorkBuddy's open platform. Not for the WorkBuddy connector packages (workbuddy-*), which follow the README's "Changing a package".
---

# Change and release the Buddy app

`buddy-app-cn` is Meshy 3D's Buddy app in WorkBuddy's China market: a chat home with Meshy's work modes, where it opens, and the studio page, with Meshy's scene capsules in the chat beside it, which works through the `meshy-3d` connector that `workbuddy-cn` ships. The README's [The Buddy app](../../../README.md#the-buddy-app) says how it is built. A release is a pull request, a package built from `main`, and an upload that the open platform account holder makes in WorkBuddy.

## 1. Make the change

| To change | Edit |
|---|---|
| The studio UI the app shows | `host.buddy_app.studio_url` in `targets/buddy-app-cn.yaml` |
| A text of a tab, the home, a mode, a scene, a template or a guide card | the same key in both `base/buddy-app/locales/zh-CN.json` and `en.json` |
| The app's description (card and detail page) | `description` in `layers/host/buddy-app.yaml` |
| The scenes or templates the chat beside the studio offers, or their order | `conversation.scenes` in `layers/host/buddy-app.yaml`, then the keys it names in both locale files, `assets/capsule-<group>-<scene>.svg` for a new scene, and `prompts/<group>.txt` for a new group. Keep every scene in the one mode: WorkBuddy's chat shows the default mode's scenes alone, with no way to pick another. The home shows the same scenes, a mode per group in their order: a new group is also a new home mode, in `new_task.modes`, with `assets/mode-<group>.svg` and its title in both locale files |
| The home's modes, the templates it offers before a scene is chosen, its guide cards, or the tab the app opens on | `new_task` and `default_tab` in `layers/host/buddy-app.yaml`. A template is `<group>.<scene>.<template>` of the scenes; a guide card goes to a home mode or a tab, and its texts are `home.guides.<id>.title` and `.description` in both locale files. WorkBuddy shows three guide cards at most |
| What the app adds to the agent's instructions | `base/buddy-app/prompts/meshy.txt` for every message, `prompts/<group>.txt` for a scene of that group. WorkBuddy puts the first before the second and keeps 16,000 characters of the two together. A home mode's prompt is `meshy.txt`, `prompts/home.txt` and its group's, which the build joins in that order into `prompts/home-<group>.txt`: `home.txt` is for the home alone. The build refuses any of these past 16,000 characters. A rule every group needs goes in `meshy.txt` alone. Its last section gives each group's key rules in short, for a message sent with no scene: when a group's file changes one of them, change it there too. The Meshy server's tool descriptions and instructions come first, and `meshy.txt` opens by saying so. Do not write in the prompts what the server decides (what to ask, the models, face counts, sizes and other settings, prices, what a plan may download), nor a default of your own for a setting, and do not have a template ask the user for one. Keep the one rule the prompts share with the server, in the server's sense: ask what the model is for in one question, only where the conversation does not show it, then wait, and never ask for a model, a face count or another setting. WorkBuddy may not give its model the server's instructions, so the prompts must still say it |
| The studio page itself | `base/buddy-app/shell/`, with its tests in `tests/buddy-app/` |
| The origins the pages may reach | `host.buddy_app.csp` in the target |
| The page bridge methods the shell calls | `permissions` in the host layer |

A new studio UI build:

- Pin the build Meshy's China-site MCP server pins for WorkBuddy, so that the app and the connector's cards show the same UI. It is the `app.js` that the studio page the server serves for `open_meshy_studio` loads.
- Take the build on `cdn.meshy.cn`, the origin the target's `host.buddy_app.csp.script_domains` lists. The schema checks only the address's shape, `https://<host>/webapp-build-assets/chatgpt-app/<64-character hash>/app.js`, whatever the host. The build then checks that the host is in `script_domains`, and that `app.html` loads the address as a module script.
- Check that the build answers before you pin it: `curl -sSI <studio_url> | head -1` shows `HTTP/2 200`.

## 2. Bump the version

Bump `version` in `targets/buddy-app-cn.yaml` for every change to the package's files: a patch for a correction, a minor version for a new studio UI, new texts or new scenes. The studio UI address and the version go together. A version that has never been uploaded may take more changes under its number. A change to the host layer or to `base/buddy-app/` changes this package only; a change to `layers/site/cn.yaml` changes every China-site package.

## 3. Build and check

From the repo root (README, *Usage*):

```bash
.venv/bin/python build.py --write-snapshots buddy-app-cn
.venv/bin/python -m unittest discover -s tests
.venv/bin/python build.py --check
node --test "tests/buddy-app/*.test.js"
.venv/bin/python build.py buddy-app-cn       # dist/buddy-app-cn-<version>.zip
```

On a Mac with WorkBuddy installed, also run WorkBuddy's own package validator on the unzipped package:

```bash
version=2.0.0                # the target's version
dir=$(mktemp -d) && unzip -q "dist/buddy-app-cn-$version.zip" -d "$dir"
node "/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/resources/plugins/workbuddy-builtin/builtin-plugins/workbuddy-creator-tools/shared/scripts/validate-buddy-app.mjs" "$dir"
```

It must print `"valid": true` and exit 0. Version 2.0.0 gets two warnings (no description and no icon for the studio tab) and the i18n audit's findings (no `brand.summary`, `brand.summaryEn` or `brand.nameEn`, Chinese in the default text file, the app's name written as it is). Anything beyond those, read before you go on.

## 4. Open the pull request

Commit the change with `snapshots/buddy-app-cn/`, so that the pull request shows exactly what the package will hold. Say in it what users will see change, and for a new studio UI, the old and the new address. CI runs the tests, the snapshot check and the shell's tests.

## 5. Build the package from `main`

After the merge:

```bash
git checkout main && git pull --ff-only
.venv/bin/python build.py buddy-app-cn
```

This gives `dist/buddy-app-cn-<version>.zip`, and its SHA-256 in `dist/SHA256SUMS` and `dist/build-report.json`. Hand the zip and the report to the open platform account holder.

## 6. Upload, review and publish

The holder of Meshy's WorkBuddy open platform account does this in WorkBuddy, with WorkBuddy's built-in publishing skill:

1. Unzip the package into a new, empty folder (`mktemp -d`).
2. In a WorkBuddy chat, say 「更新我在开放平台的buddy应用」.
3. Confirm Meshy's organization, and choose the existing Meshy 3D app. Never create a new app: users and links stay with the existing one. When the skill asks which local app to publish, point it at the folder.
4. The skill checks the app's name, summary and description in both languages. The package has no English name and no summaries of its own (`brand.nameEn`, `brand.summary`, `brand.summaryEn`), so the skill asks for them. Answer from the package's `buddy-app.json`: the English name is `brand.title` (`Meshy 3D`), the Chinese summary `brand.description`, and the English summary `brand.descriptionEn`.
5. Give these, and every other answer, as answers only. Do not let WorkBuddy write them, or anything else, into the unzipped folder, or fix a warning in its files: the upload must be what the repo built. A change belongs here, as a new version.
6. The skill binds a copy of the package, staged in a folder of its own, to the app's ID on the open platform. That ID is never written in this repo. It checks the copy, then asks before it uploads: confirm.
7. After the upload, it gives a preview link that colleagues in the same organization can open. Open the preview, and before you go on, check that it opens on 对话 with the three modes, the templates and the guide cards, and that a request there opens Meshy's asset preview beside the chat. Then on Meshy 工作室, check that the tab connects Meshy and shows the studio with its Home, composer and your models, with nothing cut off and no gap at its foot, and that the chat beside it, closed at first, offers all twenty scene capsules.
8. It asks before it submits the version for review: confirm. It reports the review's progress.
9. Once the version is approved, it asks before it publishes, and to which audience: confirm. The version that is live stays live until then.

Upload, review and publish each need their own confirmation. If the preview or the review finds a problem, make the fix here, as a new version through sections 1 to 5, and upload that.

## 7. After the first publish

In a follow-up pull request, set `published: true` in `targets/buddy-app-cn.yaml`. From then on, the app's `id` and the China site's `mcp.server_key` stay as they are.
