"""WorkBuddy Buddy app (Buddy App 2.0): buddy-app.json and one extension with the app's tabs, pages and texts.

A Buddy app is not a connector package (exporters/workbuddy.py): it holds no
server settings and no skill. It names the WorkBuddy connector it works with by
mcp.server_key, the key that package files Meshy's server under, so the two
take it from one place (layers/site/).

The layout and field names are WorkBuddy's Buddy App 2.0 package format, and
the files are those WorkBuddy's own app toolkit packed from a first build of
the same app (2.0.0, 2026-12), file for file but for the pages and what has
changed in the app since (README). Like that toolkit,
the exporter loads WorkBuddy's page bridge (wb.js) first in every page and
allows its origin in csp.scriptDomains.

From host.buddy_app.source (base/buddy-app/):
  locales/<locale>.json   every text but the description, which is config's
  prompts/<mode>.txt      what each work mode adds to the agent's instructions
  assets/                 mode-<mode>.svg and capsule-<mode>-<scene>.svg
  shell/                  the studio page, as workbench/studio/
The locale keys, icon names and prompt files follow the ids in new_task, and
each must exist and be used: the exporter refuses a missing or a stray one.
"""

import json
import re
from html.parser import HTMLParser
from pathlib import PurePosixPath

# The locale each language's file is named after.
LOCALES = {"zh": "zh-CN", "en": "en"}
# extension.json's id: no dots, at most 128 characters.
EXTENSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
# WorkBuddy's page bridge, which defines window.wb.
BRIDGE = '<script src="https://www.workbuddy.cn/wb.js"></script>'
BRIDGE_ORIGIN = "https://www.workbuddy.cn"
CSP = {"script_domains": "scriptDomains", "frame_domains": "frameDomains",
       "resource_domains": "resourceDomains", "connect_domains": "connectDomains"}
# The tabs: the chat home, and the studio page with its shell.
HOME_TAB, STUDIO_TAB = "home", "studio"
STUDIO = "workbench/studio"
# The page main.js frames, which loads the studio UI.
STUDIO_UI_PAGE = "app.html"
# The most a mode's prompt (systemPromptAppendFile) may hold, in characters
# as WorkBuddy counts them: UTF-16 code units, a JavaScript string's length.
PROMPT_LIMIT = 16_000
# Elements whose scripts a browser that runs scripts never starts.
INERT = {"template", "noscript"}
DESCRIPTION_KEY = "app.description"
FOLDERS = ("locales/", "prompts/", "assets/", "shell/")


def export(config, sources):
    app = config["host"].get("buddy_app")
    if app is None:
        raise ValueError("the buddy_app exporter needs host.buddy_app (layers/host/buddy-app.yaml)")
    if "buddy_app" not in sources:
        raise ValueError("the buddy_app exporter needs the app's files (host.buddy_app.source)")
    if "skill" in sources or "cli_skills" in sources:
        raise ValueError("a Buddy app ships no skill: the connector package carries it")
    files = sources["buddy_app"]
    stray = [path for path in files if not path.startswith(FOLDERS)]
    if stray:
        raise ValueError(f"base/{app['source']}/ holds files the app has no place for: {', '.join(stray)}")

    app_id, key = config["id"], config["mcp"]["server_key"]
    extension_id = f"buddy-{app_id}"
    if not EXTENSION_ID.match(extension_id):
        raise ValueError(f"id {app_id!r} makes no WorkBuddy extension id")
    new_task = app["new_task"]
    if new_task["default_mode"] not in new_task["modes"]:
        raise ValueError(f"host.buddy_app.new_task.default_mode {new_task['default_mode']!r} is not one of its modes")

    root = f"extensions/{extension_id}"
    logo = "logo" + PurePosixPath(config["assets"]["icon"]).suffix
    home, keys, assets, prompts = _home(app_id, new_task)
    nls = _nls(config, app, files, keys)
    csp = _csp(app, files)
    out = {
        "buddy-app.json": _json(_buddy(config)),
        f"{root}/extension.json": _json(_extension(config, app, extension_id, logo, home, csp)),
        f"{root}/distribution.request.json": _json({
            "grantedPermissions": app["permissions"],
            "grantedResources": {"connectors": [key]},
            "csp": csp,
        }),
        **{f"{root}/{name}": data for name, data in nls.items()},
        f"{root}/assets/{logo}": sources["icon"],
    }
    if f"assets/{logo}" in files:
        raise ValueError(f"base/{app['source']}/assets/{logo} would replace the app's icon (assets.icon)")
    _check_used(app, files, "assets/", assets)
    _check_used(app, files, "prompts/", prompts)
    for path in sorted(assets | prompts):
        out[f"{root}/{path}"] = files[path]
    for path in sorted(prompts):
        text = files[path].decode()
        if not text.strip():
            raise ValueError(f"base/{app['source']}/{path} is empty")
        length = len(text.encode("utf-16-le")) // 2
        if length > PROMPT_LIMIT:
            raise ValueError(f"base/{app['source']}/{path} holds {length} characters, more than {PROMPT_LIMIT}"
                             " (UTF-16 code units, as WorkBuddy counts)")
    pages = {path[len("shell/"):]: data for path, data in files.items() if path.startswith("shell/")}
    if "index.html" not in pages:
        raise ValueError(f"base/{app['source']}/shell/ has no index.html, the studio tab's page")
    if STUDIO_UI_PAGE not in pages:
        raise ValueError(f"base/{app['source']}/shell/ has no {STUDIO_UI_PAGE}, the page that loads the studio UI")
    if app["studio_url"] not in _module_scripts(pages[STUDIO_UI_PAGE].decode()):
        raise ValueError(f"shell/{STUDIO_UI_PAGE} loads host.buddy_app.studio_url in no module script")
    for name, data in sorted(pages.items()):
        out[f"{root}/{STUDIO}/{name}"] = _with_bridge(name, data) if name.endswith(".html") else data
    return out


def _buddy(config):
    # The format's plain fields are Chinese and its *En fields English.
    return {
        "manifestVersion": 1,
        "id": config["id"],
        "name": config["display_name"]["zh"],
        "version": config["version"],
        "brand": {
            "title": config["display_name"]["zh"],
            "description": config["description"]["zh"],
            "descriptionEn": config["description"]["en"],
        },
    }


def _extension(config, app, extension_id, logo, home, csp):
    key = config["mcp"]["server_key"]
    studio = {"id": STUDIO_TAB, "name": "%tab.studio%", "closable": False, "url": f"./{STUDIO}/index.html"}
    return {
        "id": extension_id,
        "name": config["display_name"]["zh"],
        "version": config["version"],
        "description": f"%{DESCRIPTION_KEY}%",
        "resources": {"connectors": [key], "mcp": [f"connector:{key}"]},
        "csp": csp,
        "ui": {
            "browserApps": [{
                "id": f"{extension_id}.app",
                "name": config["display_name"]["zh"],
                "icon": f"./assets/{logo}",
                "defaultTabId": app["default_tab"],
                "when": f"buddyApp.loaded.{config['id']}",
                "companionChat": {
                    "enabled": app["companion_chat"]["enabled"],
                    "defaultOpen": app["companion_chat"]["default_open"],
                },
                "tabs": [home, studio],
            }]
        },
        "customFields": {"buddyApp": {"appId": config["id"]}},
    }


def _home(app_id, new_task):
    """The chat home's tab, and the locale keys, icons and prompt files it names."""
    keys = ["tab.newTask", "tab.studio", "home.header.title", "home.chatInput.placeholder"]
    assets, prompts, modes = set(), set(), []
    for mode, scenes in new_task["modes"].items():
        icon, prompt = f"assets/mode-{mode}.svg", f"prompts/{mode}.txt"
        assets.add(icon)
        prompts.add(prompt)
        keys.append(f"home.modes.{mode}.title")
        entries = []
        for scene, templates in scenes.items():
            scene_id = f"{mode}.{scene}"
            capsule = f"assets/capsule-{mode}-{scene}.svg"
            assets.add(capsule)
            prefix = f"home.scenes.{scene_id}"
            keys.append(f"{prefix}.title")
            entries.append({
                "id": scene_id,
                "title": f"%{prefix}.title%",
                "icon": f"./{capsule}",
                "templates": [{
                    "id": template,
                    "title": f"%{prefix}.templates.{template}.title%",
                    "prompt": f"%{prefix}.templates.{template}.prompt%",
                } for template in templates],
            })
            keys += [f"{prefix}.templates.{t}.{part}" for t in templates for part in ("title", "prompt")]
        modes.append({
            "id": mode,
            "title": f"%home.modes.{mode}.title%",
            "icon": f"./{icon}",
            "systemPromptAppendFile": f"./{prompt}",
            "scenes": entries,
        })
    tab = {
        "id": HOME_TAB,
        "name": "%tab.newTask%",
        "url": f"/home/{app_id}",
        "newTask": {
            "title": "%home.header.title%",
            "placeholder": "%home.chatInput.placeholder%",
            "defaultModeId": new_task["default_mode"],
            "workModes": modes,
        },
    }
    return tab, keys, assets, prompts


def _nls(config, app, files, keys):
    """The extension's text files: one per locale, and the default language's again as the fallback."""
    texts = {}
    for language, locale in LOCALES.items():
        path = f"locales/{locale}.json"
        if path not in files:
            raise ValueError(f"base/{app['source']}/{path} is missing")
        strings = json.loads(files[path])
        if DESCRIPTION_KEY in strings:
            raise ValueError(f"base/{app['source']}/{path} holds {DESCRIPTION_KEY}: the description is config's")
        missing = [k for k in keys if k not in strings]
        unused = [k for k in strings if k not in set(keys)]
        if missing or unused:
            raise ValueError(f"base/{app['source']}/{path}: "
                             + "; ".join(filter(None, [missing and f"no text for {', '.join(missing)}",
                                                       unused and f"no use for {', '.join(unused)}"])))
        empty = [k for k, v in strings.items() if not isinstance(v, str) or not v.strip()]
        if empty:
            raise ValueError(f"base/{app['source']}/{path}: empty texts for {', '.join(empty)}")
        texts[language] = _json({DESCRIPTION_KEY: config["description"][language], **strings})
    stray = sorted(p for p in files if p.startswith("locales/")
                   and p not in {f"locales/{locale}.json" for locale in LOCALES.values()})
    if stray:
        raise ValueError(f"base/{app['source']}/ holds locales the app has no place for: {', '.join(stray)}")
    return {
        "extension.nls.json": texts[app["language"]],
        **{f"extension.nls.{LOCALES[language].lower()}.json": text for language, text in texts.items()},
    }


def _csp(app, files):
    csp = {CSP[name]: list(app["csp"][name]) for name in CSP}
    if BRIDGE_ORIGIN in csp["scriptDomains"]:
        raise ValueError(f"host.buddy_app.csp.script_domains lists {BRIDGE_ORIGIN}, which the exporter adds for wb.js")
    studio_origin = "/".join(app["studio_url"].split("/")[:3])
    if studio_origin not in csp["scriptDomains"]:
        raise ValueError(f"host.buddy_app.csp.script_domains does not allow the studio UI's {studio_origin}")
    csp["scriptDomains"].append(BRIDGE_ORIGIN)
    return csp


def _check_used(app, files, folder, used):
    present = {path for path in files if path.startswith(folder)}
    missing, unused = sorted(used - present), sorted(present - used)
    if missing:
        raise ValueError(f"base/{app['source']}/ lacks {', '.join(missing)}")
    if unused:
        raise ValueError(f"base/{app['source']}/ holds {', '.join(unused)}, which new_task does not name")


class _ModuleScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []
        self.inert = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in INERT:
            self.inert += 1
        elif tag == "script" and not self.inert and attrs.get("type") == "module" and attrs.get("src"):
            self.sources.append(attrs["src"])

    def handle_endtag(self, tag):
        if tag in INERT and self.inert:
            self.inert -= 1


def _module_scripts(html):
    """The addresses a page loads as module scripts: not those in comments, text,
    a <template> or a <noscript>."""
    parser = _ModuleScripts()
    parser.feed(html)
    parser.close()
    return parser.sources


def _with_bridge(name, data):
    text = data.decode()
    if BRIDGE in text:
        raise ValueError(f"shell/{name} loads wb.js itself: the exporter adds it")
    if text.count("<head>") != 1:
        raise ValueError(f"shell/{name} needs one <head> to load wb.js in")
    return text.replace("<head>", "<head>" + BRIDGE).encode()


def _json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
