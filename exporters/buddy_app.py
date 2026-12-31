"""WorkBuddy Buddy app (Buddy App 2.0): buddy-app.json and one extension: the app's tabs, scenes, pages and texts.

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

The app has two tabs. The first, home, is WorkBuddy's own chat home (newTask),
with a work mode per group of scenes. The second is the studio page, with
WorkBuddy's chat beside it. That chat offers the browser app's
conversation.modes while it is empty, but shows the scenes of the default mode
alone, with no way to pick another, so there is one mode, defaultSelected,
holding every scene. There WorkBuddy reads only the fields it knows, and warns
of and drops any other: a mode is named by modeId.

A scene is <group>.<scene>. WorkBuddy adds a mode's prompt to the agent's
instructions for every message, and a chosen scene's after it. In the chat
beside the studio, the mode's (prompts/<mode>.txt) holds what every group
shares, with each group's key rules in short for a message sent with no scene,
and each group's (prompts/<group>.txt) holds the rest. A home mode is one
group, so its prompt is three joined here, as WorkBuddy joins two: the chat's
mode prompt, the home's own (prompts/home.txt) and the group's. Its scenes add
none. Each joined prompt must fit PROMPT_LIMIT.

From host.buddy_app.source (base/buddy-app/):
  locales/<locale>.json   every text but the description, which is config's
  prompts/                <mode>.txt, home.txt and <group>.txt
  assets/                 capsule-<group>-<scene>.svg and mode-<group>.svg;
                          the chat's mode takes the app's icon
  shell/                  the studio page, as workbench/studio/
The locale keys, icon names and prompt files follow the ids in conversation
and new_task, and each must exist and be used: the exporter refuses a missing
or a stray one.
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
# The tabs: WorkBuddy's chat home, and the studio page with its shell.
HOME_TAB, STUDIO_TAB = "home", "studio"
# What the home adds to the agent's instructions, between the chat's mode's
# prompt and a group's, and the joined prompt the extension holds per home mode.
HOME_PROMPT = f"prompts/{HOME_TAB}.txt"
HOME_MODE_PROMPT = "prompts/home-{mode}.txt"
# The id of the home's one group of guide cards, which WorkBuddy does not show.
GUIDES = "start"
STUDIO = "workbench/studio"
# The page main.js frames, which loads the studio UI.
STUDIO_UI_PAGE = "app.html"
# The most the instructions a session takes from the app may hold, in
# characters as WorkBuddy counts them: UTF-16 code units, a JavaScript
# string's length. WorkBuddy trims the mode's prompt and the chosen scene's,
# joins them with PROMPT_JOIN, and cuts what is past the limit.
PROMPT_LIMIT = 16_000
PROMPT_JOIN = "\n\n"
# The white space JavaScript's String.prototype.trim() takes off, ECMAScript's
# WhiteSpace and LineTerminator, as WorkBuddy trims a prompt. It is not
# str.strip()'s: it takes U+FEFF, and leaves U+001C-U+001F and U+0085.
JS_WHITE_SPACE = ("\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
                  "\u2028\u2029\u202f\u205f\u3000\ufeff")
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

    root = f"extensions/{extension_id}"
    logo = "logo" + PurePosixPath(config["assets"]["icon"]).suffix
    chat, keys, assets, prompts = _conversation(app["conversation"], logo)
    home, home_keys, home_assets, home_prompts = _home(app_id, app, extension_id, chat, logo)
    assets |= home_assets
    nls = _nls(config, app, files, [*home_keys, "tab.studio", *keys])
    csp = _csp(app, files)
    out = {
        "buddy-app.json": _json(_buddy(config)),
        f"{root}/extension.json": _json(_extension(config, app, extension_id, logo, home, chat, csp)),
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
    _check_used(app, files, "prompts/", prompts | {HOME_PROMPT})
    for path in sorted(assets | prompts):
        out[f"{root}/{path}"] = files[path]
    texts = {path: _js_trim(files[path].decode()) for path in prompts | {HOME_PROMPT}}
    empty = sorted(path for path, text in texts.items() if not text)
    if empty:
        raise ValueError(f"base/{app['source']}/{empty[0]} is empty")
    mode_prompt = f"prompts/{app['conversation']['mode']}.txt"
    for path in sorted(prompts - {mode_prompt}):
        length = _utf16_length(texts[mode_prompt] + PROMPT_JOIN + texts[path])
        if length > PROMPT_LIMIT:
            raise ValueError(f"base/{app['source']}/{mode_prompt} and {path} hold {length} characters together,"
                             f" more than {PROMPT_LIMIT} (UTF-16 code units, as WorkBuddy counts the mode's prompt"
                             " and a scene's joined)")
    # A home mode's prompt, joined here as WorkBuddy joins a mode's and a scene's.
    for joined, group_prompt in sorted(home_prompts.items()):
        if joined in files:
            raise ValueError(f"base/{app['source']}/{joined} has the name of the prompt the exporter joins for a"
                             " home mode")
        parts = [mode_prompt, HOME_PROMPT, group_prompt]
        text = PROMPT_JOIN.join(texts[path] for path in parts)
        length = _utf16_length(text)
        if length > PROMPT_LIMIT:
            raise ValueError(f"base/{app['source']}/{', '.join(parts)} hold {length} characters joined for {joined},"
                             f" more than {PROMPT_LIMIT} (UTF-16 code units, as WorkBuddy counts a home mode's"
                             " prompt)")
        out[f"{root}/{joined}"] = (text + "\n").encode()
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


def _extension(config, app, extension_id, logo, home, chat, csp):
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
                "conversation": chat,
                "tabs": [home, studio],
            }]
        },
        "customFields": {"buddyApp": {"appId": config["id"]}},
    }


def _conversation(conversation, logo):
    """The companion chat's one work mode with every scene, and the locale keys, icons and prompt files they name."""
    mode = conversation["mode"]
    prompt = f"prompts/{mode}.txt"
    if prompt == HOME_PROMPT:
        raise ValueError(f"host.buddy_app.conversation.mode: {mode!r} would take the home's {HOME_PROMPT}")
    keys, assets, prompts, scenes = [f"home.modes.{mode}.title"], set(), {prompt}, []
    for scene_id, templates in conversation["scenes"].items():
        group, _, scene = scene_id.partition(".")
        if not group or not scene or "." in scene:
            raise ValueError(f"host.buddy_app.conversation.scenes: {scene_id!r} is not <group>.<scene>")
        if group == mode:
            raise ValueError(f"host.buddy_app.conversation.scenes: {scene_id!r} is in a group named as the mode,"
                             f" whose {prompt} every message already takes")
        capsule, group_prompt = f"assets/capsule-{group}-{scene}.svg", f"prompts/{group}.txt"
        if group_prompt == HOME_PROMPT:
            raise ValueError(f"host.buddy_app.conversation.scenes: {scene_id!r} is in a group whose prompt would be"
                             f" the home's {HOME_PROMPT}")
        assets.add(capsule)
        prompts.add(group_prompt)
        prefix = f"home.scenes.{scene_id}"
        keys.append(f"{prefix}.title")
        scenes.append({
            "id": scene_id,
            "title": f"%{prefix}.title%",
            "icon": f"./{capsule}",
            "systemPromptAppendFile": f"./{group_prompt}",
            "templates": [{
                "id": template,
                "title": f"%{prefix}.templates.{template}.title%",
                "prompt": f"%{prefix}.templates.{template}.prompt%",
            } for template in templates],
        })
        keys += [f"{prefix}.templates.{t}.{part}" for t in templates for part in ("title", "prompt")]
    chat = {"modes": {"defaultSelected": mode, "items": [{
        "modeId": mode,
        "title": f"%home.modes.{mode}.title%",
        "icon": f"./assets/{logo}",
        "systemPromptAppendFile": f"./{prompt}",
        "scenes": scenes,
    }]}}
    return chat, keys, assets, prompts


def _home(app_id, app, extension_id, chat, logo):
    """WorkBuddy's chat home: a work mode per group of the chat's scenes, the templates offered before a scene is
    chosen and the guide cards. With the locale keys and icons it names, and per home mode, the joined prompt it
    names and the group's prompt it is joined from."""
    new_task, scenes = app["new_task"], chat["modes"]["items"][0]["scenes"]
    keys = ["tab.newTask", "home.header.title", "home.chatInput.placeholder"]
    groups = {}
    for scene in scenes:
        groups.setdefault(scene["id"].partition(".")[0], []).append(scene)
    modes, assets, prompts = [], set(), {}
    for mode in new_task["modes"]:
        if mode not in groups:
            raise ValueError(f"host.buddy_app.new_task.modes: {mode!r} is no group of conversation.scenes")
        icon, prompt = f"assets/mode-{mode}.svg", HOME_MODE_PROMPT.format(mode=mode)
        assets.add(icon)
        prompts[prompt] = f"prompts/{mode}.txt"
        keys.append(f"home.modes.{mode}.title")
        modes.append({
            "id": mode,
            "title": f"%home.modes.{mode}.title%",
            "icon": f"./{icon}",
            "systemPromptAppendFile": f"./{prompt}",
            # The mode's prompt holds the group's: a scene adds nothing more.
            "scenes": [{k: v for k, v in scene.items() if k != "systemPromptAppendFile"} for scene in groups[mode]],
        })
    left_out = sorted(set(groups) - set(new_task["modes"]))
    if left_out:
        raise ValueError(f"host.buddy_app.new_task.modes leaves out the scenes of {', '.join(left_out)}")
    if new_task["default_mode"] not in new_task["modes"]:
        raise ValueError(f"host.buddy_app.new_task.default_mode {new_task['default_mode']!r} is not one of its modes")
    by_id = {scene["id"]: scene for scene in scenes}
    templates = []
    for template_id in new_task["templates"]:
        scene_id, _, template = template_id.rpartition(".")
        found = [t for t in by_id.get(scene_id, {}).get("templates", []) if t["id"] == template]
        if not found:
            raise ValueError(f"host.buddy_app.new_task.templates: {template_id!r} is no <scene>.<template> of"
                             " conversation.scenes")
        templates.append({"id": template_id, "title": found[0]["title"], "prompt": found[0]["prompt"]})
    names = [guide["id"] for guide in new_task["guides"]]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise ValueError(f"host.buddy_app.new_task.guides: two guides are named {twice[0]!r}")
    guides, shipped = [], {f"assets/{logo}"} | assets | {scene["icon"].removeprefix("./") for scene in scenes}
    for guide in new_task["guides"]:
        if ("mode" in guide) == ("tab" in guide):
            raise ValueError(f"host.buddy_app.new_task.guides: {guide['id']!r} needs a mode or a tab to go to, one of"
                             " the two")
        if "mode" in guide and guide["mode"] not in new_task["modes"]:
            raise ValueError(f"host.buddy_app.new_task.guides: {guide['id']!r} goes to {guide['mode']!r}, no home mode")
        if "tab" in guide and guide["tab"] not in (HOME_TAB, STUDIO_TAB):
            raise ValueError(f"host.buddy_app.new_task.guides: {guide['id']!r} goes to {guide['tab']!r}, no tab")
        if f"assets/{guide['icon']}" not in shipped:
            raise ValueError(f"host.buddy_app.new_task.guides: {guide['id']!r} shows {guide['icon']!r}, which the"
                             " package does not hold in assets/")
        prefix = f"home.guides.{guide['id']}"
        keys += [f"{prefix}.title", f"{prefix}.description"]
        guides.append({
            "title": f"%{prefix}.title%",
            "description": f"%{prefix}.description%",
            "target": f"mode:{guide['mode']}" if "mode" in guide else f"browserApp:{extension_id}.app/{guide['tab']}",
            "icon": f"./assets/{guide['icon']}",
        })
    tab = {
        "id": HOME_TAB,
        "name": "%tab.newTask%",
        "url": f"/home/{app_id}",
        "newTask": {
            "title": "%home.header.title%",
            "placeholder": "%home.chatInput.placeholder%",
            "defaultModeId": new_task["default_mode"],
            "templates": templates,
            "workModes": modes,
            "onboarding": [{"id": GUIDES, "guides": guides}],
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
        raise ValueError(f"base/{app['source']}/ holds {', '.join(unused)}, which no scene or mode names")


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


def _js_trim(text):
    """`text` as JavaScript's trim() leaves it."""
    return text.strip(JS_WHITE_SPACE)


def _utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


def _json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
