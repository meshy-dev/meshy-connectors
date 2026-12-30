---
name: release-buddy-app
description: Change and release Meshy 3D's Buddy app for WorkBuddy (target buddy-app-cn). Use when moving the app to a new studio UI build, changing its texts, work modes, prompts, icons or shell pages, bumping its version, building its package, or putting a new version on WorkBuddy's open platform. Not for the WorkBuddy connector packages (workbuddy-*), which follow the README's "Changing a package".
---

# Change and release the Buddy app

`buddy-app-cn` is Meshy 3D's Buddy app in WorkBuddy's China market: a chat home with Meshy's work modes and the studio page, which works through the `meshy-3d` connector that `workbuddy-cn` ships. The README's [The Buddy app](../../../README.md#the-buddy-app) says how it is built. A release is a pull request, a package built from `main`, and an upload that the open platform account holder makes in WorkBuddy.

## 1. Make the change

| To change | Edit |
|---|---|
| The studio UI the app shows | `host.buddy_app.studio_url` in `targets/buddy-app-cn.yaml` |
| A text on the home, a tab or a template | the same key in both `base/buddy-app/locales/zh-CN.json` and `en.json` |
| The app's description (card and detail page) | `description` in `layers/host/buddy-app.yaml` |
| The work modes, scenes or templates | `new_task` in `layers/host/buddy-app.yaml`, then the keys it names in both locale files, `assets/capsule-<mode>-<scene>.svg` for a new scene, and `assets/mode-<mode>.svg` and `prompts/<mode>.txt` for a new mode |
| What a mode adds to the agent's instructions | `base/buddy-app/prompts/<mode>.txt` (at most 16,000 characters) |
| The studio page itself | `base/buddy-app/shell/`, with its tests in `tests/buddy-app/` |
| The origins the pages may reach | `host.buddy_app.csp` in the target |
| The page bridge methods the shell calls | `permissions` in the host layer |

A new studio UI build:

- Pin the build Meshy's China-site MCP server pins for WorkBuddy, so that the app and the connector's cards show the same UI. It is the `app.js` that the studio page the server serves for `open_meshy_studio` loads.
- It must be on `cdn.meshy.cn`, under `webapp-build-assets/chatgpt-app/<64-character hash>/app.js`. The schema checks that shape, and the build checks that `script_domains` allows the build's origin.
- Check that the build answers before you pin it: `curl -sSI <studio_url> | head -1` shows `HTTP/2 200`.

## 2. Bump the version

Bump `version` in `targets/buddy-app-cn.yaml` for every change to the package's files: a patch for a correction, a minor version for a new studio UI, new texts or new modes. The studio UI address and the version go together. A change to the host layer or to `base/buddy-app/` changes this package only; a change to `layers/site/cn.yaml` changes every China-site package.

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
rm -rf /tmp/buddy-app && mkdir /tmp/buddy-app && unzip -q dist/buddy-app-cn-*.zip -d /tmp/buddy-app
node "/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/resources/plugins/workbuddy-builtin/builtin-plugins/workbuddy-creator-tools/shared/scripts/validate-buddy-app.mjs" /tmp/buddy-app
```

It must print `"valid": true` and exit 0. Version 2.0.0 gets three warnings (no templates on the home before a capsule is chosen, no description and no icon for the studio tab) and the i18n audit's findings (no `brand.summary`, `brand.summaryEn` or `brand.nameEn`, Chinese in the default text file, the app's name written as it is). Anything beyond those, read before you go on.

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

1. Unzip the package into a new, empty folder.
2. In a WorkBuddy chat, say 「更新我在开放平台的buddy应用」.
3. Confirm Meshy's organization, and choose the existing Meshy 3D app. Never create a new app: users and links stay with the existing one. When the skill asks which local app to publish, point it at the folder.
4. The skill binds the package to the app's ID on the open platform. That ID is never written in this repo. It checks the package, then asks before it uploads: confirm. After the upload, it gives a preview link that colleagues in the same organization can open.
5. It asks before it submits the version for review: confirm. It reports the review's progress.
6. Once the version is approved, it asks before it publishes, and to which audience: confirm. The version that is live stays live until then.

Upload, review and publish each need their own confirmation. If the review rejects the version, make the fix here, as a new version through steps 1 to 5, and upload that.

## 7. After the first publish

In a follow-up pull request, set `published: true` in `targets/buddy-app-cn.yaml`. From then on, the app's `id` and the China site's `mcp.server_key` stay as they are.
