import json
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build  # noqa: E402
import cli_skills  # noqa: E402

# Bridge methods the Buddy app's shell calls but does not ask for, and why.
OPTIONAL_BRIDGE_METHODS = {
    "navigation.openExternal": "an advanced permission WorkBuddy grants apart; the shell uses it only where offered",
}
# `.` or `?.`, with any white space around it.
_MEMBER = r"\s*\??\.\s*"
# wb.<namespace>.<method>( and wb.<namespace>.<method>?.(
BRIDGE_CALL = re.compile(r"\bwb" + _MEMBER + r"([a-z][A-Za-z]*)" + _MEMBER + r"([a-z][A-Za-z]*)\s*(?:\?\.\s*)?\(")
BRIDGE_ALIAS = re.compile(
    # x = wb, x = wb.<namespace>, x = wb.<namespace>.<method>, { … } = wb
    r"(?<![=!<>])=(?![=>])\s*(?:[\w$]+" + _MEMBER + r")*\bwb\b(?:" + _MEMBER + r"[\w$]+){0,2}\s*[;,)\]}]"
    # { wb: other }
    r"|\bwb\s*:"
    # a namespace passed on: f(wb.<namespace>), [wb.<namespace>]
    r"|\bwb" + _MEMBER + r"[\w$]+\s*[,)\]}]"
)

# The fields WorkBuddy reads in a browser app's conversation, and those each
# kind needs. WorkBuddy warns of any other field and drops it.
CONVERSATION_FIELDS = {
    "conversation": {"modes"},
    "modes": {"defaultSelected", "items"},
    "mode": {"modeId", "title", "icon", "systemPromptAppend", "systemPromptAppendFile", "expert", "plugins", "skills",
             "scenes"},
    "scene": {"id", "title", "icon", "systemPromptAppend", "systemPromptAppendFile", "templates", "expert", "plugins",
              "skills"},
    "template": {"id", "title", "prompt", "icon"},
}
CONVERSATION_REQUIRED = {"mode": {"modeId"}, "scene": {"id", "title"}, "template": {"id", "title", "prompt"}}


# The fields of WorkBuddy's chat home (a tab's newTask) that the app toolkit's
# docs list, with systemPromptAppendFile, which the toolkit writes for a mode's
# prompt file.
NEW_TASK_FIELDS = {
    "newTask": {"title", "placeholder", "defaultModeId", "templates", "workModes", "inspirations", "onboarding"},
    "mode": {"id", "title", "scope", "icon", "order", "when", "systemPromptAppend", "systemPromptAppendFile",
             "skillRefs", "pluginRefs", "scenes"},
    "scene": {"id", "title", "icon", "templates", "inspirationIds", "defaultExpertId", "skillRefs", "pluginRefs",
              "systemPromptAppend"},
    "template": {"id", "title", "prompt", "icon"},
    "onboarding": {"id", "title", "description", "when", "guides"},
    "guide": {"title", "description", "target", "icon"},
}
NEW_TASK_REQUIRED = {"mode": {"id", "title"}, "scene": {"id", "title"}, "template": {"id", "title", "prompt"},
                     "onboarding": {"id", "guides"}, "guide": {"title", "description", "target"}}


def new_task_problems(new_task):
    """Each field of a chat home's newTask that the toolkit's docs do not list, and each they need and it lacks."""
    problems = []

    def check(value, kind, path):
        problems.extend(f"{path}.{k}: unknown" for k in sorted(set(value) - NEW_TASK_FIELDS[kind]))
        problems.extend(f"{path}.{k}: missing" for k in sorted(NEW_TASK_REQUIRED.get(kind, set()) - set(value)))

    check(new_task, "newTask", "newTask")
    for i, template in enumerate(new_task.get("templates", [])):
        check(template, "template", f"newTask.templates[{i}]")
    for i, mode in enumerate(new_task.get("workModes", [])):
        check(mode, "mode", f"newTask.workModes[{i}]")
        for j, scene in enumerate(mode.get("scenes", [])):
            check(scene, "scene", f"newTask.workModes[{i}].scenes[{j}]")
            for k, template in enumerate(scene.get("templates", [])):
                check(template, "template", f"newTask.workModes[{i}].scenes[{j}].templates[{k}]")
    for i, group in enumerate(new_task.get("onboarding", [])):
        check(group, "onboarding", f"newTask.onboarding[{i}]")
        for j, guide in enumerate(group.get("guides", [])):
            check(guide, "guide", f"newTask.onboarding[{i}].guides[{j}]")
    return problems


def conversation_problems(conversation):
    """Each field of a browser app's conversation that WorkBuddy would drop, and each it needs and lacks."""
    problems = []

    def check(value, kind, path):
        problems.extend(f"{path}.{k}: unknown" for k in sorted(set(value) - CONVERSATION_FIELDS[kind]))
        problems.extend(f"{path}.{k}: missing" for k in sorted(CONVERSATION_REQUIRED.get(kind, set()) - set(value)))

    check(conversation, "conversation", "conversation")
    modes = conversation.get("modes", {})
    check(modes, "modes", "conversation.modes")
    for i, mode in enumerate(modes.get("items", [])):
        check(mode, "mode", f"conversation.modes.items[{i}]")
        for j, scene in enumerate(mode.get("scenes", [])):
            check(scene, "scene", f"conversation.modes.items[{i}].scenes[{j}]")
            for k, template in enumerate(scene.get("templates", [])):
                check(template, "template", f"conversation.modes.items[{i}].scenes[{j}].templates[{k}]")
    return problems


def prompt_sections(text):
    """A prompt's lines under each `## ` heading, by heading, in order."""
    sections, lines = {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            lines = sections.setdefault(line[3:], [])
        elif lines is not None:
            lines.append(line)
    return sections


def strip_js_comments(source):
    """`source` without its // and /* */ comments; string and template literals
    stay as they are. Enough for the shell, which has no regular expression
    literals."""
    out, i = [], 0
    while i < len(source):
        if source.startswith("//", i):
            end = source.find("\n", i)
            i = len(source) if end < 0 else end
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end < 0:
                raise ValueError("an unclosed /* comment")
            out.append(" ")
            i = end + 2
        elif source[i] in "'\"`":
            end = i + 1
            while end < len(source) and source[end] != source[i]:
                end += 2 if source[end] == "\\" else 1
            out.append(source[i:end + 1])
            i = end + 1
        else:
            out.append(source[i])
            i += 1
    return "".join(out)


class MergeTest(unittest.TestCase):
    def merge(self, base, layer):
        overrides = []
        return build.merge(base, layer, "layer.yaml", overrides), overrides

    def test_objects_merge_key_by_key(self):
        out, _ = self.merge({"mcp": {"url": "a", "timeout_ms": 1}}, {"mcp": {"url": "b"}})
        self.assertEqual(out, {"mcp": {"url": "b", "timeout_ms": 1}})

    def test_arrays_replace(self):
        out, _ = self.merge({"examples": {"zh": ["a", "b"]}}, {"examples": {"zh": ["c"]}})
        self.assertEqual(out["examples"]["zh"], ["c"])

    def test_null_deletes(self):
        out, overrides = self.merge({"host": {"ui_cards": True, "workbuddy": {}}}, {"host": {"workbuddy": None}})
        self.assertEqual(out, {"host": {"ui_cards": True}})
        self.assertEqual((overrides[0].key, overrides[0].after), ("host.workbuddy", None))

    def test_deleting_what_nothing_set_fails(self):
        with self.assertRaisesRegex(build.BuildError, "deletes host.workbuddy, which nothing set"):
            self.merge({"host": {}}, {"host": {"workbuddy": None}})

    def test_setting_the_same_value_fails(self):
        with self.assertRaisesRegex(build.BuildError, "sets mcp.url to the value it already has"):
            self.merge({"mcp": {"url": "a"}}, {"mcp": {"url": "a"}})

    def test_changes_are_reported_and_first_sets_are_not(self):
        _, overrides = self.merge({"version": "0.1.0"}, {"version": "0.1.1", "id": "meshy"})
        self.assertEqual([(o.key, o.layer, o.before, o.after) for o in overrides],
                         [("version", "layer.yaml", "0.1.0", "0.1.1")])

    def test_the_input_is_left_alone(self):
        base = {"mcp": {"url": "a"}}
        self.merge(base, {"mcp": {"url": "b"}})
        self.assertEqual(base, {"mcp": {"url": "a"}})


class VariableTest(unittest.TestCase):
    def test_a_variable_may_name_another(self):
        config = {"skill": {"name": "{{ mcp.server_key }}-skill"}, "mcp": {"server_key": "meshy-3d"},
                  "title": "{{ skill.name }}"}
        self.assertEqual(build.expand(config, config)["title"], "meshy-3d-skill")

    def test_an_unknown_variable_fails(self):
        with self.assertRaisesRegex(build.BuildError, "names nothing"):
            build.expand_text("{{ mcp.server_key }}", {"mcp": {}})

    def test_a_cycle_fails(self):
        config = {"a": "{{ b }}", "b": "{{ a }}"}
        with self.assertRaisesRegex(build.BuildError, "refer to each other"):
            build.expand(config, config)

    def test_an_object_cannot_be_inlined(self):
        with self.assertRaisesRegex(build.BuildError, "not a string or a number"):
            build.expand_text("{{ mcp }}", {"mcp": {"url": "a"}})


class SchemaTest(unittest.TestCase):
    def test_a_layer_may_hold_any_subset(self):
        build.validate({"mcp": {"url": "https://mcp.meshy.cn/mcp"}}, "layer.yaml", partial=True)

    def test_a_misspelt_key_fails(self):
        with self.assertRaisesRegex(build.BuildError, "'ulr' was unexpected"):
            build.validate({"mcp": {"ulr": "https://x"}}, "layer.yaml", partial=True)

    def test_a_null_in_a_layer_deletes_and_passes_the_schema(self):
        build.validate({"skill": None, "host": {"ui_cards": True}}, "layer.yaml", partial=True)

    def test_a_wrong_type_fails_in_a_layer(self):
        with self.assertRaisesRegex(build.BuildError, "mcp.timeout_ms"):
            build.validate({"mcp": {"timeout_ms": "30s"}}, "layer.yaml", partial=True)

    def test_a_merged_target_needs_every_required_field(self):
        config = build.render("workbuddy-cn").config
        del config["version"]
        with self.assertRaisesRegex(build.BuildError, "'version' is a required property"):
            build.validate(config, "workbuddy-cn", partial=False)

    def test_patterns_apply_after_the_merge(self):
        config = build.render("workbuddy-cn").config
        config["mcp"]["url"] = "http://mcp.meshy.cn/mcp"
        with self.assertRaisesRegex(build.BuildError, "mcp.url"):
            build.validate(config, "workbuddy-cn", partial=False)


class LayerOrderTest(unittest.TestCase):
    def test_site_host_env(self):
        build.check_layer_order(["site/ai", "host/workbuddy", "env/staging"], "t.yaml")

    def test_out_of_order_fails(self):
        with self.assertRaisesRegex(build.BuildError, "must run site, host, env"):
            build.check_layer_order(["host/workbuddy", "site/ai"], "t.yaml")

    def test_two_of_a_dimension_fail(self):
        with self.assertRaisesRegex(build.BuildError, "must run site, host, env"):
            build.check_layer_order(["site/ai", "site/cn"], "t.yaml")

    def test_an_unknown_dimension_fails(self):
        with self.assertRaisesRegex(build.BuildError, "is not site"):
            build.check_layer_order(["region/cn"], "t.yaml")


class TargetsTest(unittest.TestCase):
    def test_every_target_matches_its_snapshot(self):
        for path in sorted(build.TARGETS.glob("*.yaml")):
            with self.subTest(target=path.stem):
                self.assertEqual(build.snapshot_diff(build.render(path.stem)), [])

    def test_the_skill_takes_the_server_key(self):
        self.assertIn("skills/meshy-3d-skill/SKILL.md", build.render("workbuddy-cn").files)
        self.assertIn("skills/meshy-skill/SKILL.md", build.render("workbuddy-ai").files)
        self.assertIn("skills/meshy-skill/SKILL.md", build.render("minimax-ai").files)
        self.assertIn("skills/meshy-3d-skill/SKILL.md", build.render("kimi-cn").files)
        self.assertIn("skills/meshy-skill/SKILL.md", build.render("kimi-ai").files)

    def test_the_skill_carries_the_packages_version(self):
        for target in ("workbuddy-cn", "minimax-ai", "kimi-ai"):
            rendered = build.render(target)
            skill = rendered.files[f"skills/{rendered.config['skill']['name']}/SKILL.md"].decode()
            with self.subTest(target=target):
                self.assertEqual(cli_skills.frontmatter(skill)["version"], rendered.config["version"])

    def test_the_skill_names_only_hosted_tools(self):
        known = cli_skills.known_words(build.load_yaml(build.BASE / "connector.yaml")["skill"]["hosted_tools"])
        text = (build.BASE / "skill/SKILL.md").read_text()
        self.assertEqual(cli_skills.unknown_words(text, known), [])

    def test_hosted_skill_guards_lod_fingers_and_existing_rig_height(self):
        text = (build.BASE / "skill/SKILL.md").read_text()
        # Item 3: do not regenerate a replacement model as an LOD for an existing T3/quad model.
        self.assertNotIn("每一级用各自的 `target_polycount` 重新生成", text)
        self.assertIn("不能自动重新生成冒充 LOD", text)
        # Item 2: quad + include_fingers incompatibility must not silently drop fingers or auto-charge.
        self.assertIn("不要静默去掉 `include_fingers`", text)
        # Item 4: preserve existing character dimensions when only rigging unless height change is requested.
        self.assertNotIn("工具说明写着用户没说就不填，这里仍然要填", text)
        self.assertIn("只给已有角色绑骨且用户没要求改尺寸时，不要传 `height_meters`", text)

    def test_the_build_stops_when_the_skill_names_an_unknown_tool(self):
        real = build.read_base

        def with_a_made_up_tool(relative):
            text = real(relative)
            return text + b"\n`make_other_thing`\n" if relative == "skill/SKILL.md" else text

        with mock.patch.object(build, "read_base", with_a_made_up_tool):
            with self.assertRaisesRegex(build.BuildError, "`make_other_thing` is not a hosted tool"):
                build.render("workbuddy-cn")

    def test_the_kimi_packages_carry_one_set_of_texts(self):
        # The same texts in both languages; only the default language differs.
        def package(target, name):
            rendered = build.render(target)
            files = {path: content.decode().replace(f'"{name}": {{', '"<name>": {').replace(f"{name}-skill", "<name>-skill")
                     .replace(f"\nversion: {rendered.config['version']}\n", "\nversion: <version>\n")
                     for path, content in rendered.files.items()}
            interface = json.loads(files["kimi.plugin.json"])["interface"]
            for server in interface["mcpOverrides"].values():
                del server["iconUrl"]
            return files, interface

        cn, cn_interface = package("kimi-cn", "meshy-3d")
        ai, ai_interface = package("kimi-ai", "meshy")
        self.assertEqual((cn_interface["defaultLocale"], ai_interface["defaultLocale"]), ("zh-CN", "en-US"))
        self.assertEqual(cn["locales/zh-CN.json"], ai["locales/zh-CN.json"])
        self.assertEqual(cn["skills/meshy-3d-skill/SKILL.md"], ai["skills/meshy-skill/SKILL.md"])
        chinese, english = json.loads(cn["locales/zh-CN.json"]), json.loads(cn["locales/en-US.json"])
        self.assertEqual({key: cn_interface[key] for key in chinese}, chinese)
        self.assertEqual({key: ai_interface[key] for key in english}, english)

    def test_every_target_takes_its_connector_key_from_its_layers(self):
        # One key per site (and per env), so the connector package and the
        # Buddy app that names its connector cannot drift apart.
        for path in sorted(build.TARGETS.glob("*.yaml")):
            with self.subTest(target=path.stem):
                self.assertNotIn("server_key", build.load_yaml(path).get("mcp", {}))

    def test_the_buddy_app_works_through_the_connector_workbuddy_cn_ships(self):
        app, connector = build.render("buddy-app-cn"), build.render("workbuddy-cn")
        key = connector.config["mcp"]["server_key"]
        self.assertEqual(list(json.loads(connector.files["mcp.json"])["mcpServers"]), [key])
        self.assertEqual(json.loads(connector.files["connector-meta.json"])["source"], key)
        root = "extensions/buddy-meshy-3d"
        extension = json.loads(app.files[f"{root}/extension.json"])
        self.assertEqual(extension["resources"], {"connectors": [key], "mcp": [f"connector:{key}"]})
        self.assertEqual(json.loads(app.files[f"{root}/distribution.request.json"])["grantedResources"],
                         {"connectors": [key]})
        self.assertIn(f'export const CONNECTOR_ID = "{key}";'.encode(),
                      app.files[f"{root}/workbench/studio/connection.js"])

    # The scenes in the order the chat beside the studio shows them.
    BUDDY_APP_SCENES = [
        "game.image-model", "game.text-model", "print.figurine", "product.photo", "game.multi-view", "game.stylize",
        "game.rig", "game.animation", "print.chibi", "product.concept", "game.low-poly", "game.export-engine",
        "print.ornament", "print.tabletop", "print.game-figure", "print.relief", "print.print-prep",
        "product.multi-angle", "product.colorway", "product.web-ar"]

    def test_the_buddy_app_offers_every_scene_in_the_chat_beside_the_studio(self):
        rendered = build.render("buddy-app-cn")
        root = "extensions/buddy-meshy-3d"
        text = rendered.files[f"{root}/extension.json"].decode()
        app = json.loads(text)["ui"]["browserApps"][0]
        # The chat sits beside the studio, the second tab, and starts closed: the studio has its own composer.
        self.assertEqual([tab["id"] for tab in app["tabs"]], ["home", "studio"])
        self.assertEqual(app["companionChat"], {"enabled": True, "defaultOpen": False})
        conversation = app["conversation"]
        self.assertEqual(conversation_problems(conversation), [])
        # The chat shows the default mode's scenes alone: one mode, the default, holds them all.
        modes = conversation["modes"]
        self.assertEqual([mode["modeId"] for mode in modes["items"]], ["meshy"])
        self.assertEqual(modes["defaultSelected"], "meshy")
        (mode,) = modes["items"]
        self.assertEqual(mode["systemPromptAppendFile"], "./prompts/meshy.txt")
        self.assertEqual(mode["icon"], "./assets/logo.svg")
        self.assertEqual([scene["id"] for scene in mode["scenes"]], self.BUDDY_APP_SCENES)
        for scene in mode["scenes"]:
            with self.subTest(scene=scene["id"]):
                group = scene["id"].split(".")[0]
                self.assertEqual(scene["systemPromptAppendFile"], f"./prompts/{group}.txt")
                self.assertEqual(scene["icon"], f"./assets/capsule-{scene['id'].replace('.', '-')}.svg")
                self.assertEqual(len(scene["templates"]), 4)
        # Every file the mode and its scenes name is in the package.
        named = [holder[field] for holder in [mode, *mode["scenes"]] for field in ("icon", "systemPromptAppendFile")]
        self.assertEqual([path for path in named if f"{root}/{path.removeprefix('./')}" not in rendered.files], [])
        # WorkBuddy puts the mode's prompt before a scene's. The mode's holds the rules every group shares, and each
        # group's key rules in short for a message sent with no scene; each group's holds its own. No section goes
        # missing from either, and no line of the mode's is said again in a group's.
        def prompt(name):
            return rendered.files[f"{root}/prompts/{name}.txt"].decode()

        sections = prompt_sections(prompt("meshy"))
        general, plan, routing = "通用规则", "套餐和下载（遇到时如实解释，不要绕过）", "按用户要做的事分流"
        self.assertEqual(list(sections), [general, plan, routing])
        self.assertGreaterEqual(len([line for line in sections[general] if line.startswith("- ")]), 9)
        self.assertGreaterEqual(len([line for line in sections[plan] if line.startswith("- ")]), 4)
        # The Meshy server's rules come first: the general rules open by saying so, and ask what the model is for in
        # one question, never for a setting, as the server's instructions do, in case WorkBuddy does not give its
        # model the server's instructions. No prompt names a model the server no longer offers.
        first = next(line for line in sections[general] if line.startswith("- "))
        self.assertTrue(first.startswith("- Meshy 服务给的工具说明和服务器说明优先"))
        self.assertEqual(len([line for line in sections[general] if "只用一句话问用途" in line
                              and "从不问模型、面数或其他设置" in line]), 1)
        rules = {}
        for line in sections[routing]:
            if line.startswith("- "):
                group = rules.setdefault(line[2:].split("（")[0], [])
            elif line.startswith("  - "):
                group.append(line)
        # How many rules each group has, at least: this catches a rule dropped, not a limit dropped from one.
        least = {"游戏资产": 5, "3D 打印": 5, "商品建模": 3}
        self.assertEqual(list(rules), list(least))
        self.assertEqual([name for name, lines in rules.items() if len(lines) < least[name]], [])
        shared = {line for line in prompt("meshy").splitlines() if line.strip()}
        for group, headings in {
                "game": ["角色定位", "工具与流程", "生成要点", "绑骨的前提"],
                "print": ["角色定位", "工具与流程", "尺寸和格式", "不提供的能力"],
                "product": ["角色定位", "工具与流程", "注意事项"]}.items():
            with self.subTest(prompt=group):
                self.assertEqual(list(prompt_sections(prompt(group))), headings)
                self.assertEqual([line for line in prompt(group).splitlines() if line in shared], [])
                self.assertNotIn("meshy-6-lite", prompt(group))
        self.assertNotIn("meshy-6-lite", prompt("meshy"))
        # Every text the extension names is in every text file.
        keys = set(re.findall(r'"%([^%"]+)%"', text))
        for name in ("extension.nls.json", "extension.nls.zh-cn.json", "extension.nls.en.json"):
            with self.subTest(texts=name):
                self.assertEqual(sorted(keys - set(json.loads(rendered.files[f"{root}/{name}"]))), [])

    def test_the_buddy_app_opens_on_a_chat_home_with_a_mode_per_group(self):
        rendered = build.render("buddy-app-cn")
        root = "extensions/buddy-meshy-3d"
        app = json.loads(rendered.files[f"{root}/extension.json"])["ui"]["browserApps"][0]
        home, studio = app["tabs"]
        self.assertEqual(app["defaultTabId"], "home")
        self.assertEqual({k: v for k, v in home.items() if k != "newTask"},
                         {"id": "home", "name": "%tab.newTask%", "url": "/home/meshy-3d"})
        self.assertEqual(studio["url"], "./workbench/studio/index.html")
        new_task = home["newTask"]
        self.assertEqual(new_task_problems(new_task), [])
        self.assertEqual((new_task["title"], new_task["placeholder"]),
                         ("%home.header.title%", "%home.chatInput.placeholder%"))
        # A mode per group, each with that group's scenes as the chat beside the studio shows them, in its order,
        # and the default the first.
        modes = new_task["workModes"]
        self.assertEqual([mode["id"] for mode in modes], ["game", "print", "product"])
        self.assertEqual(new_task["defaultModeId"], "game")
        chat_scenes = {scene["id"]: scene for scene in app["conversation"]["modes"]["items"][0]["scenes"]}

        # These files hold no white space at their ends that JavaScript's trim() and str.strip() see apart.
        def prompt(path):
            return rendered.files[f"{root}/{path.removeprefix('./')}"].decode().strip()

        chat_prompts = [prompt(f"prompts/{name}.txt") for name in ("meshy", "game", "print", "product")]
        home_prompt = (build.BASE / "buddy-app" / "prompts" / "home.txt").read_text().strip()
        for mode in modes:
            with self.subTest(mode=mode["id"]):
                group = mode["id"]
                self.assertEqual(mode["title"], f"%home.modes.{group}.title%")
                self.assertEqual(mode["icon"], f"./assets/mode-{group}.svg")
                self.assertIn(f"{root}/assets/mode-{group}.svg", rendered.files)
                self.assertEqual([scene["id"] for scene in mode["scenes"]],
                                 [scene for scene in self.BUDDY_APP_SCENES if scene.startswith(f"{group}.")])
                # The same scenes as the chat's, but with no prompt of their own: the mode's holds the group's.
                for scene in mode["scenes"]:
                    self.assertEqual(scene, {k: v for k, v in chat_scenes[scene["id"]].items()
                                             if k != "systemPromptAppendFile"})
                # The mode's prompt is the chat's mode prompt, the home's own and the group's, joined as WorkBuddy
                # joins a mode's and a scene's, and fits WorkBuddy's limit.
                self.assertEqual(mode["systemPromptAppendFile"], f"./prompts/home-{group}.txt")
                joined = prompt(mode["systemPromptAppendFile"])
                self.assertEqual(joined, "\n\n".join([chat_prompts[0], home_prompt, prompt(f"prompts/{group}.txt")]))
                self.assertLessEqual(len(joined.encode("utf-16-le")) // 2, 16_000)
        self.assertEqual([len(mode["scenes"]) for mode in modes], [8, 7, 5])
        # The home's own prompt opens the asset preview beside the chat; the chat beside the studio has no such
        # panel, so none of its prompts asks for it.
        self.assertIn("open_meshy_studio", home_prompt)
        self.assertEqual([text for text in chat_prompts if "open_meshy_studio" in text], [])
        self.assertNotIn(f"{root}/prompts/home.txt", rendered.files)
        # Before a scene is chosen: one template of each kind, taken from the chat's scenes.
        self.assertEqual([template["id"] for template in new_task["templates"]],
                         ["game.text-model.prop", "game.image-model.art-to-3d", "print.figurine.pet",
                          "product.photo.photo"])
        for template in new_task["templates"]:
            scene, _, template_id = template["id"].rpartition(".")
            (same,) = [t for t in chat_scenes[scene]["templates"] if t["id"] == template_id]
            self.assertEqual({k: v for k, v in template.items() if k != "id"},
                             {k: v for k, v in same.items() if k != "id"})
        # Three guide cards, the last of which goes to this app's studio tab.
        (guides,) = new_task["onboarding"]
        self.assertEqual([guide["target"] for guide in guides["guides"]],
                         ["mode:game", "mode:game", f"browserApp:{app['id']}/studio"])
        self.assertEqual([guide["icon"] for guide in guides["guides"]
                          if f"{root}/{guide['icon'].removeprefix('./')}" not in rendered.files], [])

    def test_the_buddy_app_pins_its_studio_ui_and_leaves_no_variable(self):
        rendered = build.render("buddy-app-cn")
        page = rendered.files["extensions/buddy-meshy-3d/workbench/studio/app.html"]
        self.assertIn(f'src="{rendered.config["host"]["buddy_app"]["studio_url"]}"'.encode(), page)
        self.assertEqual([path for path, data in rendered.files.items()
                          if build.VARIABLE.search(data.decode(errors="ignore"))], [])

    def test_the_buddy_app_asks_for_every_bridge_method_its_shell_calls(self):
        """The package asks for every bridge method the shell calls, and no other.

        The scan relies on a convention the shell keeps, which this test holds
        it to: the shell reaches WorkBuddy's bridge only as
        `wb.<namespace>.<method>(…)`, under the name `wb`. It never assigns or
        destructures `wb`, a namespace or a method of it into another name, and
        never passes a namespace on, so no call escapes the scan by an alias.
        Comments are left out before the scan. OPTIONAL_BRIDGE_METHODS lists
        the methods called but not asked for.
        """
        config = build.render("buddy-app-cn").config["host"]["buddy_app"]
        shell = strip_js_comments("\n".join(
            path.read_text() for path in sorted((build.BASE / config["source"] / "shell").glob("*.js"))))
        self.assertEqual([m.group(0) for m in BRIDGE_ALIAS.finditer(shell)], [], "the bridge under another name")
        called = {".".join(m) for m in BRIDGE_CALL.findall(shell)}
        asked, optional = set(config["permissions"]), set(OPTIONAL_BRIDGE_METHODS)
        self.assertIn("mcp.callTool", called)
        self.assertEqual(sorted(called - optional - asked), [], "called but not asked for")
        self.assertEqual(sorted(asked - called), [], "asked for but never called")
        self.assertEqual(sorted(optional - called), [], "listed as optional but never called")
        self.assertEqual(sorted(optional & asked), [], "listed as optional but asked for")


class BridgeScanTest(unittest.TestCase):
    def test_comments_go_and_strings_stay(self):
        source = ('a(); // wb.x.y(\nb(/* wb.z.w( */ "https://h/p", \'it\\\'s // kept\', `t // ${1}`);\n'
                  '/** @type {Window & { wb?: Wb }} */')
        self.assertEqual(strip_js_comments(source), 'a(); \nb(  "https://h/p", \'it\\\'s // kept\', `t // ${1}`);\n ')

    def test_calls_in_every_spelling(self):
        source = "await wb.mcp.callTool?.(x);\nwb\n  .conversations\n  .prepareInput({});\nwb?.config?.get(k);\n" \
                 "if (wb.navigation?.openExternal) go();"
        self.assertEqual(sorted(".".join(m) for m in BRIDGE_CALL.findall(source)),
                         ["config.get", "conversations.prepareInput", "mcp.callTool"])

    def test_aliases_are_found(self):
        for line in ["const m = wb.mcp;", "const { mcp } = wb;", "const call = wb.mcp.callTool;",
                     "const { wb: bridge } = this.options;", "use(wb.mcp);", "x = this.options.wb;",
                     "const m = wb?.mcp;", "const list = [wb.connectors];"]:
            with self.subTest(line):
                self.assertIsNotNone(BRIDGE_ALIAS.search(line))

    def test_the_shell_s_own_spellings_are_no_aliases(self):
        for line in ["const { wb } = this.options;", "const { wb, server } = this.options;", "await wb.mcp.list();",
                     "new Host({ wb, server });", "if (wb.navigation?.openExternal) go();", "if (a === wb) go();",
                     "const { wb } =  (window);", "readAppearance(wb);", "x = () => wb.mcp.list();"]:
            with self.subTest(line):
                self.assertIsNone(BRIDGE_ALIAS.search(line))


class BuddyAppSchemaTest(unittest.TestCase):
    # Through build.render, as a target is built: the layers' and the target's
    # own checks, then the merged config's.
    def render_with(self, change):
        target = build.load_yaml(build.TARGETS / "buddy-app-cn.yaml")
        change(target["host"]["buddy_app"])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "buddy-app-cn.yaml").write_text(json.dumps(target))
            with mock.patch.object(build, "TARGETS", Path(tmp)):
                return build.render("buddy-app-cn")

    def test_the_target_as_it_is_renders(self):
        self.render_with(lambda app: None)

    def test_refusals(self):
        cases = {
            "'studio_url' is a required property": lambda app: app.pop("studio_url"),
            r"host.buddy_app.permissions: 'mcp.list' is not of type 'array'":
                lambda app: app.update(permissions="mcp.list"),
            r"host.buddy_app.studio_url: '.*/latest/app.js' does not match":
                lambda app: app.update(studio_url="https://cdn.meshy.cn/webapp-build-assets/chatgpt-app/latest/app.js"),
            r"host.buddy_app.csp.connect_domains.0: 'https://cdn.meshy.cn/x' does not match":
                lambda app: app["csp"].update(connect_domains=["https://cdn.meshy.cn/x"]),
            r"host.buddy_app: Additional properties are not allowed \('theme' was unexpected": lambda app: app.update(theme="dark"),
            r"host.buddy_app.conversation.scenes: 'image-model' does not match":
                lambda app: app.update(conversation={"scenes": {"image-model": ["t"]}}),
            r"host.buddy_app.default_tab: 'chat' is not one of": lambda app: app.update(default_tab="chat"),
            r"host.buddy_app.new_task.templates.0: 'game.prop' does not match":
                lambda app: app.update(new_task={"templates": ["game.prop"]}),
            r"host.buddy_app.new_task.guides: .* is too long": lambda app: app.update(new_task={"guides": [
                {"id": f"g{i}", "tab": "studio", "icon": "logo.svg"} for i in range(4)]}),
            r"host.buddy_app.new_task.guides.0.tab: 'settings' is not one of":
                lambda app: app.update(new_task={"guides": [{"id": "g", "tab": "settings", "icon": "logo.svg"}]}),
            # A null in the target deletes what the host layer set.
            r"'new_task' is a required property": lambda app: app.update(new_task=None),
        }
        for message, change in cases.items():
            with self.subTest(message), \
                    self.assertRaisesRegex(build.BuildError, "does not match schema/connector.schema.json(.|\n)*" + message):
                self.render_with(change)


class ReadAppTest(unittest.TestCase):
    def test_variables_expand_in_the_pages_alone_and_hidden_files_stay_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            for path, text in {"app/shell/main.js": "{{ mcp.server_key }}", "app/prompts/m.txt": "{{ mcp.server_key }}",
                               "app/.DS_Store": "x", "app/shell/.hidden.js": "x"}.items():
                (base / path).parent.mkdir(parents=True, exist_ok=True)
                (base / path).write_text(text)
            with mock.patch.object(build, "BASE", base):
                files = build.read_app("app", {"mcp": {"server_key": "key-x"}})
        self.assertEqual(files, {"prompts/m.txt": b"{{ mcp.server_key }}", "shell/main.js": b"key-x"})

    def test_an_unknown_variable_names_its_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            (base / "app/shell").mkdir(parents=True)
            (base / "app/shell/app.html").write_text("{{ host.nothing }}")
            with mock.patch.object(build, "BASE", base), \
                    self.assertRaisesRegex(build.BuildError, "base/app/shell/app.html: variable"):
                build.read_app("app", {"host": {}})


class WorkBuddyExporterTest(unittest.TestCase):
    # Every shipped target has the same zh and en names, and an id equal to its
    # server key, so their snapshots cannot tell those apart; this config can.
    CONFIG = {
        "id": "meshy-x", "version": "1.2.3", "published": False,
        "display_name": {"zh": "名字", "en": "Name"},
        "description": {"zh": "描述", "en": "Description"},
        "examples": {"zh": ["例子"], "en": ["Example"]},
        "skill": {"name": "meshy-x-skill", "source": "skill/SKILL.md"},
        "mcp": {"url": "https://mcp.example/mcp", "transport": "streamable-http", "auth": "oauth",
                "timeout_ms": 1500, "server_key": "meshy-key"},
        "assets": {"icon": "assets/icon.svg"},
        "host": {"ui_cards": True, "workbuddy": {"min_version": "9.9.9"}},
    }

    def export(self, config=None):
        import json
        from exporters import workbuddy
        files = workbuddy.export(config or self.CONFIG, {"skill": "skill text", "icon": b"<svg/>"})
        return files, json.loads(files["connector-meta.json"]), json.loads(files["mcp.json"])

    def test_fields_land_where_workbuddy_reads_them(self):
        files, meta, servers = self.export()
        self.assertEqual(
            {k: meta[k] for k in ("name", "name_zh", "name_en", "description", "description_zh",
                                  "description_en", "source", "version", "examples_zh", "examples_en",
                                  "minWorkbuddyVersion")},
            {"name": "Name", "name_zh": "名字", "name_en": "Name", "description": "Description",
             "description_zh": "描述", "description_en": "Description", "source": "meshy-x",
             "version": "1.2.3", "examples_zh": ["例子"], "examples_en": ["Example"],
             "minWorkbuddyVersion": "9.9.9"})
        self.assertEqual(meta["server_auth"]["data"]["mcp_oauth"]["server_url"], "https://mcp.example/mcp")
        self.assertEqual(servers, {"mcpServers": {"meshy-key": {"type": "streamableHttp",
                                                              "url": "https://mcp.example/mcp", "timeout": 1500}}})
        self.assertEqual(files["skills/meshy-x-skill/SKILL.md"], b"skill text")
        self.assertEqual(files["icon.svg"], b"<svg/>")

    def test_it_needs_the_workbuddy_host_layer(self):
        config = dict(self.CONFIG, host={"ui_cards": True})
        with self.assertRaisesRegex(ValueError, "needs host.workbuddy"):
            self.export(config)


class MiniMaxExporterTest(unittest.TestCase):
    # zh and en differ, and the id differs from the server key, so a field taken
    # from the wrong one shows.
    CONFIG = {
        "id": "meshy-x", "version": "1.2.3", "published": False, "author": "Author",
        "display_name": {"zh": "名字", "en": "Name"},
        "description": {"zh": "描述", "en": "Description"},
        "examples": {"zh": ["例子"], "en": ["Example one", "Example two"]},
        "skill": {"name": "meshy-key-skill", "source": "skill/SKILL.md"},
        "mcp": {"url": "https://mcp.example/mcp", "transport": "streamable-http", "auth": "oauth",
                "timeout_ms": 1500, "server_key": "meshy-key"},
        "assets": {"icon": "assets/icon.png"},
        "host": {"ui_cards": False, "minimax": {"provider": "provider-x", "category": "Studio", "language": "en"}},
    }

    def export(self, config=None):
        import json
        from exporters import minimax
        files = minimax.export(config or self.CONFIG, {"skill": "skill text", "icon": b"png"})
        return files, json.loads(files[".minimax-plugin/plugin.json"])

    def test_fields_land_where_minimax_reads_them(self):
        files, manifest = self.export()
        self.assertEqual(manifest, {
            "schemaVersion": 1, "name": "meshy-x", "displayName": "Name", "version": "1.2.3",
            "description": "Description", "author": "Author", "icon": "icon.png", "category": "Studio",
            "exampleQueries": ["Example one", "Example two"], "apps": ["meshy-x.app.json"], "mcpServers": [],
            "skills": ["skills/meshy-key-skill/SKILL.md"]})
        self.assertEqual(files["meshy-x.app.json"], b'{\n  "schemaVersion": 1,\n  "provider": "provider-x"\n}\n')
        self.assertEqual(files["skills/meshy-key-skill/SKILL.md"], b"skill text")
        self.assertEqual(files["icon.png"], b"png")
        self.assertEqual(sorted(files), [".minimax-plugin/plugin.json", "icon.png", "meshy-x.app.json",
                                         "skills/meshy-key-skill/SKILL.md"])

    def test_the_language_picks_the_texts(self):
        minimax = dict(self.CONFIG["host"]["minimax"], language="zh")
        _, manifest = self.export(dict(self.CONFIG, host={"ui_cards": False, "minimax": minimax}))
        self.assertEqual((manifest["displayName"], manifest["description"], manifest["exampleQueries"]),
                         ("名字", "描述", ["例子"]))

    def test_refusals(self):
        cases = {
            "needs host.minimax": dict(self.CONFIG, host={"ui_cards": False}),
            "not a MiniMax plugin name": dict(self.CONFIG, id="3d-meshy"),
            "at most 3 examples": dict(self.CONFIG, examples={"zh": ["例子"], "en": ["a", "b", "c", "d"]}),
            "not assets/icon.svg": dict(self.CONFIG, assets={"icon": "assets/icon.svg"}),
        }
        for message, config in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.export(config)


class KimiExporterTest(unittest.TestCase):
    # Every value differs from every other, and the id from the server key, so a
    # field taken from the wrong one or the wrong language shows.
    CONFIG = {
        "id": "meshy-x", "version": "1.2.3", "published": False, "author": "Author",
        "display_name": {"zh": "名字", "en": "Name"},
        "description": {"zh": "描述", "en": "Description"},
        "examples": {"zh": ["例子"], "en": ["Example one", "Example two"]},
        "skill": {"name": "meshy-key-skill", "source": "skill/SKILL.md"},
        "mcp": {"url": "https://mcp.example/mcp", "transport": "streamable-http", "auth": "oauth",
                "timeout_ms": 1500, "server_key": "meshy-key"},
        "assets": {"icon": "assets/icon.svg"},
        "host": {"ui_cards": False, "kimi": {
            "language": "zh",
            "short_description": {"zh": "短", "en": "Short"},
            "server_description": {"zh": "服务", "en": "Server"},
            "skill_display_name": {"zh": "技能", "en": "Skill"},
            "skill_description": {"zh": "技能描述", "en": "Skill line"},
            "keywords": ["keyword"],
            "website_url": "https://web.example",
            "icon_url": "https://icon.example/i.png",
            "brand_color": {"light": "#111111", "dark": "#222222"}}},
    }

    def export(self, config=None):
        from exporters import kimi
        return kimi.export(config or self.CONFIG, {"skill": "skill text", "icon": b"<svg/>"})

    def with_kimi(self, **changes):
        return dict(self.CONFIG, host={"ui_cards": False, "kimi": dict(self.CONFIG["host"]["kimi"], **changes)})

    def test_fields_land_where_kimi_reads_them(self):
        files = self.export()
        self.assertEqual(sorted(files), ["kimi.plugin.json", "locales/en-US.json", "locales/zh-CN.json",
                                         "skills/meshy-key-skill/SKILL.md"])
        self.assertEqual(json.loads(files["kimi.plugin.json"]), {
            "$schema": "https://statics.kimi.ai/catalog/schemas/kimi.plugin.schema.json",
            "name": "meshy-x", "version": "1.2.3", "description": "Description", "keywords": ["keyword"],
            "author": "Author", "homepage": "https://web.example", "skills": "./skills/",
            "interface": {
                "defaultLocale": "zh-CN", "locales": "./locales/", "displayName": "名字", "shortDescription": "短",
                "longDescription": "描述", "developerName": "Author", "tryPrompts": ["例子"],
                "mcpOverrides": {"meshy-key": {"displayName": "名字", "description": "服务",
                                               "iconUrl": "https://icon.example/i.png"}},
                "skillOverrides": {"meshy-key-skill": {"displayName": "技能", "description": "技能描述"}},
                "websiteURL": "https://web.example", "iconUrl": "https://icon.example/i.png", "hostKind": "hosted",
                "brandColor": {"light": "#111111", "dark": "#222222"}},
            "mcpServers": {"meshy-key": {"url": "https://mcp.example/mcp", "transport": "http", "auth": "oauth",
                                         "toolTimeoutMs": 1500}}})
        self.assertEqual(json.loads(files["locales/en-US.json"]), {
            "displayName": "Name", "shortDescription": "Short", "longDescription": "Description",
            "developerName": "Author", "tryPrompts": ["Example one", "Example two"],
            "mcpOverrides": {"meshy-key": {"displayName": "Name", "description": "Server"}},
            "skillOverrides": {"meshy-key-skill": {"displayName": "Skill", "description": "Skill line"}}})
        self.assertEqual(files["skills/meshy-key-skill/SKILL.md"], b"skill text")

    def test_the_language_picks_the_manifest_and_the_locale_file(self):
        files = self.export(self.with_kimi(language="en"))
        interface = json.loads(files["kimi.plugin.json"])["interface"]
        self.assertEqual((interface["defaultLocale"], interface["displayName"], interface["shortDescription"],
                          interface["longDescription"], interface["tryPrompts"]),
                         ("en-US", "Name", "Short", "Description", ["Example one", "Example two"]))
        locale = json.loads(files["locales/zh-CN.json"])
        self.assertEqual((locale["displayName"], locale["shortDescription"], locale["longDescription"],
                          locale["tryPrompts"]), ("名字", "短", "描述", ["例子"]))
        self.assertNotIn("locales/en-US.json", files)

    def test_refusals(self):
        cases = {
            "needs host.kimi": dict(self.CONFIG, host={"ui_cards": False}),
            "needs skill": None,
            "not a Kimi plugin name": dict(self.CONFIG, id="Meshy"),
            "short_description.en: at most 20": self.with_kimi(short_description={"zh": "短", "en": "S" * 21}),
            "short_description.zh: at most 20": self.with_kimi(short_description={"zh": "短。", "en": "Short"}),
            "short_description.en: at most 20 characters, no trailing": self.with_kimi(
                short_description={"zh": "短", "en": "Short)"}),
            "description.zh is over 500": dict(self.CONFIG, description={"zh": "描" * 501, "en": "Description"}),
            "description.en is over 500": dict(self.CONFIG, description={"zh": "描述", "en": "D" * 501}),
            "not a Kimi try prompt": dict(self.CONFIG, examples={"zh": ["例子？"], "en": ["Example"]}),
        }
        for message, config in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                if config is None:
                    from exporters import kimi
                    kimi.export(self.CONFIG, {"icon": b""})
                else:
                    self.export(config)

    def test_texts_at_their_limits_pass(self):
        config = dict(self.with_kimi(short_description={"zh": "短" * 20, "en": "S" * 20}),
                      description={"zh": "描" * 500, "en": "D" * 500}, examples={"zh": ["例" * 60], "en": ["E" * 60]})
        self.assertIn("kimi.plugin.json", self.export(config))

    def test_a_long_or_slash_prompt_is_refused(self):
        for prompt in ("E" * 61, "/meshy make a chest", "Make a chest.", "Make a chest (GLB)", 'Make a "chest"'):
            with self.subTest(prompt), self.assertRaisesRegex(ValueError, "not a Kimi try prompt"):
                self.export(dict(self.CONFIG, examples={"zh": ["例子"], "en": [prompt]}))


class OpenAIExporterTest(unittest.TestCase):
    # Every value differs from every other, so a field taken from the wrong one shows.
    REVIEW = {
        "test_cases": {
            "positive": [{"description": f"p{i}", "prompt": f"pp{i}", "tools_triggered": f"t{i}",
                          "expected_behavior": f"e{i}"} for i in range(5)],
            "negative": [{"description": f"n{i}", "prompt": f"np{i}"} for i in range(3)],
        },
        "demo_recording_url": "https://demo.example/v.mp4",
        "commerce": False,
        "commerce_description": "No sales.",
    }
    CONFIG = {
        "id": "meshy-x", "version": "1.2.3", "published": False, "author": "Author",
        "display_name": {"zh": "名字", "en": "Name"},
        "description": {"zh": "描述", "en": "Description"},
        "examples": {"zh": ["例子"], "en": ["Prompt one", "Prompt two"]},
        "cli_skills": {},
        "mcp": {"url": "https://mcp.example/mcp", "transport": "streamable-http", "auth": "oauth",
                "timeout_ms": 1500, "server_key": "meshy-key"},
        "assets": {"icon": "assets/icon.svg", "license": "openai/LICENSE"},
        "host": {"ui_cards": True, "openai": {
            "short_description": "Short", "long_description": "Long", "category": "Category",
            "capabilities": ["Capability"], "keywords": ["keyword"], "license": "MIT",
            "website_url": "https://web.example", "support_url": "https://support.example",
            "privacy_policy_url": "https://privacy.example", "terms_of_service_url": "https://terms.example",
            "brand_color": "#111111", "brand_color_dark": "#222222", "oauth_client": "cimd",
            "server_description": "Server line",
            "skills": {"skill-a": {"display_name": "Skill A", "short_description": "Does A",
                                   "default_prompt": "Use $skill-a now."}},
            "review": REVIEW, "release_notes": "Notes"}},
    }
    SOURCES = {"icon": b"<svg/>", "license": b"license text",
               "cli_skills": {"skill-a": {"SKILL.md": b"skill", "references/x.md": b"x"}}}

    def export(self, config=None, sources=None):
        from exporters import openai
        files = openai.export(config or self.CONFIG, sources or self.SOURCES)
        return files, json.loads(files["plugin.json"]), json.loads(files["mcp.json"])

    def test_fields_land_where_openai_reads_them(self):
        files, manifest, servers = self.export()
        ui = manifest["extensions"]["com.openai"]["interface"]
        self.assertEqual(
            {k: manifest[k] for k in ("name", "version", "description", "author", "homepage", "license", "keywords")},
            {"name": "meshy-x", "version": "1.2.3", "description": "Description",
             "author": {"name": "Author", "url": "https://web.example"}, "homepage": "https://web.example",
             "license": "MIT", "keywords": ["keyword"]})
        self.assertEqual(ui, {
            "displayName": "Name", "shortDescription": "Short", "longDescription": "Long", "developerName": "Author",
            "category": "Category", "capabilities": ["Capability"], "websiteURL": "https://web.example",
            "supportURL": "https://support.example", "privacyPolicyURL": "https://privacy.example",
            "termsOfServiceURL": "https://terms.example", "defaultPrompt": ["Prompt one", "Prompt two"],
            "brandColor": "#111111", "brandColorDark": "#222222", "composerIcon": "./assets/composer-icon.svg",
            "logo": "./assets/logo.svg"})
        self.assertEqual(manifest["extensions"]["com.openai"]["review"], self.REVIEW)
        self.assertEqual(manifest["extensions"]["com.openai"]["publication"], {"release_notes": "Notes"})
        self.assertEqual(servers["mcpServers"], {"meshy-key": {
            "type": "streamable-http", "url": "https://mcp.example/mcp",
            "extensions": {"com.openai": {"auth": {"type": "oauth", "client": {"mode": "cimd"}}}}}})
        self.assertEqual(files["skills/skill-a/agents/openai.yaml"].decode(), "\n".join([
            "interface:",
            '  display_name: "Skill A"',
            '  short_description: "Does A"',
            '  icon_small: "./assets/meshy-composer-icon.svg"',
            '  default_prompt: "Use $skill-a now."',
            "dependencies:",
            "  tools:",
            '    - type: "mcp"',
            '      value: "meshy-key"',
            '      description: "Server line"',
            '      transport: "streamable_http"',
            '      url: "https://mcp.example/mcp"',
            ""]))
        self.assertEqual(sorted(files), [
            "LICENSE", "assets/composer-icon.svg", "assets/logo.svg", "mcp.json", "plugin.json",
            "skills/skill-a/SKILL.md", "skills/skill-a/agents/openai.yaml",
            "skills/skill-a/assets/meshy-composer-icon.svg", "skills/skill-a/references/x.md"])
        self.assertEqual(files["LICENSE"], b"license text")
        self.assertEqual({files[p] for p in files if p.endswith(".svg")}, {b"<svg/>"})
        self.assertNotIn(b"requires_local_executor", files["plugin.json"])

    def test_refusals(self):
        openai = self.CONFIG["host"]["openai"]
        skill = openai["skills"]["skill-a"]

        def with_openai(**changes):
            return dict(self.CONFIG, host={"ui_cards": True, "openai": dict(openai, **changes)})

        cases = {
            "needs host.openai": (dict(self.CONFIG, host={"ui_cards": True}), None),
            "needs cli_skills": (None, {"icon": b"", "license": b""}),
            "needs assets.license": (None, {"icon": b"", "cli_skills": self.SOURCES["cli_skills"]}),
            "display_name.en is over 30": (dict(self.CONFIG, display_name={"zh": "名", "en": "N" * 31}), None),
            "at most 3 different prompts": (dict(self.CONFIG, examples={"zh": ["例"], "en": ["a", "b", "c", "d"]}), None),
            "cli_skills ships": (with_openai(skills={"skill-b": skill}), None),
            "does not name": (with_openai(skills={"skill-a": dict(skill, default_prompt="Use it.")}), None),
        }
        for message, (config, sources) in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.export(config, sources)

    def test_a_plan_to_buy_or_a_pricing_link_is_refused(self):
        for text in ("See https://www.meshy.ai/pricing.", "https://www.meshy.ai/settings/subscription?x=1", "It needs a Paid plan."):
            skills = {"skill-a": {"SKILL.md": b"skill", "references/x.md": text.encode()}}
            with self.subTest(text), self.assertRaisesRegex(ValueError, "skills/skill-a/references/x.md holds"):
                self.export(sources=dict(self.SOURCES, cli_skills=skills))
        notes = dict(self.CONFIG["host"]["openai"], release_notes="Now on every paid plan.")
        with self.assertRaisesRegex(ValueError, "plugin.json holds 'paid plan'"):
            self.export(dict(self.CONFIG, host={"ui_cards": True, "openai": notes}))


class BuddyAppExporterTest(unittest.TestCase):
    # Every value differs from every other, and English is the default
    # language, so a field taken from the wrong one or the wrong language shows.
    STUDIO = "https://cdn.example/webapp-build-assets/chatgpt-app/" + "a" * 64 + "/app.js"
    CONFIG = {
        "id": "app-x", "version": "1.2.3", "published": False, "author": "Author",
        "display_name": {"zh": "名字", "en": "Name"},
        "description": {"zh": "描述", "en": "Description"},
        "examples": {"zh": ["例子"], "en": ["Example"]},
        "mcp": {"url": "https://mcp.example/mcp", "transport": "streamable-http", "auth": "oauth",
                "timeout_ms": 1500, "server_key": "key-x"},
        "assets": {"icon": "assets/icon.svg"},
        "host": {"ui_cards": True, "buddy_app": {
            "source": "app", "language": "en", "default_tab": "studio",
            "companion_chat": {"enabled": True, "default_open": False},
            "permissions": ["mcp.list", "mcp.callTool"],
            "new_task": {"default_mode": "g", "modes": ["g"], "templates": ["g.s.t"],
                         "guides": [{"id": "u", "tab": "studio", "icon": "logo.svg"}]},
            "conversation": {"mode": "m", "scenes": {"g.s": ["t"]}},
            "studio_url": STUDIO,
            "csp": {"script_domains": ["https://cdn.example"], "frame_domains": ["https://f.example"],
                    "resource_domains": ["https://r.example"], "connect_domains": ["https://c.example"]}}},
    }
    HOME_KEYS = ["tab.newTask", "home.header.title", "home.chatInput.placeholder"]
    KEYS = [*HOME_KEYS, "home.modes.g.title", "home.guides.u.title", "home.guides.u.description", "tab.studio",
            "home.modes.m.title", "home.scenes.g.s.title", "home.scenes.g.s.templates.t.title",
            "home.scenes.g.s.templates.t.prompt"]

    def files(self, **changes):
        files = {
            "locales/zh-CN.json": json.dumps({k: f"中{k}" for k in self.KEYS}).encode(),
            "locales/en.json": json.dumps({k: f"en {k}" for k in self.KEYS}).encode(),
            "prompts/m.txt": b"mode prompt",
            "prompts/home.txt": b"home prompt",
            "prompts/g.txt": b"group prompt",
            "assets/capsule-g-s.svg": b"<svg>scene</svg>",
            "assets/mode-g.svg": b"<svg>group</svg>",
            "shell/index.html": b"<html><head><title>x</title></head></html>",
            "shell/app.html": f'<html><head></head><script type="module" src="{self.STUDIO}"></script></html>'.encode(),
            "shell/main.js": b"// <head>",
        }
        files.update(changes)
        return {path: data for path, data in files.items() if data is not None}

    def export(self, config=None, files=None):
        from exporters import buddy_app
        return buddy_app.export(config or self.CONFIG, {"icon": b"<svg>logo</svg>", "buddy_app": files or self.files()})

    def with_app(self, **changes):
        return dict(self.CONFIG, host={"ui_cards": True, "buddy_app": dict(self.CONFIG["host"]["buddy_app"], **changes)})

    def with_home(self, **changes):
        return self.with_app(new_task=dict(self.CONFIG["host"]["buddy_app"]["new_task"], **changes))

    def app_files(self, scenes, modes, guides=("u",), **changes):
        """The files for an app with these scenes in the chat, these home modes and guides of these ids."""
        keys = [*self.HOME_KEYS, "tab.studio", "home.modes.m.title"]
        keys += [f"home.modes.{mode}.title" for mode in modes]
        keys += [f"home.guides.{guide}.{part}" for guide in guides for part in ("title", "description")]
        keys += [k for scene, templates in scenes.items() for k in [f"home.scenes.{scene}.title"] + [
            f"home.scenes.{scene}.templates.{t}.{part}" for t in templates for part in ("title", "prompt")]]
        groups = {scene.split(".")[0] for scene in scenes}
        return self.files(**{
            "locales/zh-CN.json": json.dumps({k: f"中{k}" for k in keys}).encode(),
            "locales/en.json": json.dumps({k: f"en {k}" for k in keys}).encode(),
            "prompts/g.txt": None, "assets/capsule-g-s.svg": None, "assets/mode-g.svg": None,
            **{f"prompts/{group}.txt": f"prompt {group}".encode() for group in groups},
            **{f"assets/mode-{mode}.svg": b"<svg/>" for mode in modes},
            **{f"assets/capsule-{scene.replace('.', '-')}.svg": b"<svg/>" for scene in scenes},
            **changes,
        })

    def test_fields_land_where_workbuddy_reads_them(self):
        files = self.export()
        root = "extensions/buddy-app-x"
        # prompts/home.txt goes into the home mode's joined prompt alone.
        self.assertEqual(sorted(files), ["buddy-app.json"] + [f"{root}/{p}" for p in [
            "assets/capsule-g-s.svg", "assets/logo.svg", "assets/mode-g.svg", "distribution.request.json",
            "extension.json", "extension.nls.en.json", "extension.nls.json", "extension.nls.zh-cn.json",
            "prompts/g.txt", "prompts/home-g.txt", "prompts/m.txt", "workbench/studio/app.html",
            "workbench/studio/index.html", "workbench/studio/main.js"]])
        self.assertEqual(json.loads(files["buddy-app.json"]), {
            "manifestVersion": 1, "id": "app-x", "name": "名字", "version": "1.2.3",
            "brand": {"title": "名字", "description": "描述", "descriptionEn": "Description"}})
        csp = {"scriptDomains": ["https://cdn.example", "https://www.workbuddy.cn"],
               "frameDomains": ["https://f.example"], "resourceDomains": ["https://r.example"],
               "connectDomains": ["https://c.example"]}
        self.assertEqual(json.loads(files[f"{root}/extension.json"]), {
            "id": "buddy-app-x", "name": "名字", "version": "1.2.3", "description": "%app.description%",
            "resources": {"connectors": ["key-x"], "mcp": ["connector:key-x"]},
            "csp": csp,
            "ui": {"browserApps": [{
                "id": "buddy-app-x.app", "name": "名字", "icon": "./assets/logo.svg", "defaultTabId": "studio",
                "when": "buddyApp.loaded.app-x", "companionChat": {"enabled": True, "defaultOpen": False},
                "conversation": {"modes": {"defaultSelected": "m", "items": [{
                    "modeId": "m", "title": "%home.modes.m.title%", "icon": "./assets/logo.svg",
                    "systemPromptAppendFile": "./prompts/m.txt", "scenes": [{
                        "id": "g.s", "title": "%home.scenes.g.s.title%", "icon": "./assets/capsule-g-s.svg",
                        "systemPromptAppendFile": "./prompts/g.txt", "templates": [{
                            "id": "t", "title": "%home.scenes.g.s.templates.t.title%",
                            "prompt": "%home.scenes.g.s.templates.t.prompt%"}]}]}]}},
                "tabs": [
                    {"id": "home", "name": "%tab.newTask%", "url": "/home/app-x", "newTask": {
                        "title": "%home.header.title%", "placeholder": "%home.chatInput.placeholder%",
                        "defaultModeId": "g",
                        "templates": [{"id": "g.s.t", "title": "%home.scenes.g.s.templates.t.title%",
                                       "prompt": "%home.scenes.g.s.templates.t.prompt%"}],
                        "workModes": [{
                            "id": "g", "title": "%home.modes.g.title%", "icon": "./assets/mode-g.svg",
                            "systemPromptAppendFile": "./prompts/home-g.txt", "scenes": [{
                                "id": "g.s", "title": "%home.scenes.g.s.title%", "icon": "./assets/capsule-g-s.svg",
                                "templates": [{"id": "t", "title": "%home.scenes.g.s.templates.t.title%",
                                               "prompt": "%home.scenes.g.s.templates.t.prompt%"}]}]}],
                        "onboarding": [{"id": "start", "guides": [{
                            "title": "%home.guides.u.title%", "description": "%home.guides.u.description%",
                            "target": "browserApp:buddy-app-x.app/studio", "icon": "./assets/logo.svg"}]}]}},
                    {"id": "studio", "name": "%tab.studio%", "closable": False,
                     "url": "./workbench/studio/index.html"}]}]},
            "customFields": {"buddyApp": {"appId": "app-x"}}})
        self.assertEqual(files[f"{root}/prompts/home-g.txt"], b"mode prompt\n\nhome prompt\n\ngroup prompt\n")
        self.assertEqual(json.loads(files[f"{root}/distribution.request.json"]), {
            "grantedPermissions": ["mcp.list", "mcp.callTool"], "grantedResources": {"connectors": ["key-x"]},
            "csp": csp})
        english = json.loads(files[f"{root}/extension.nls.en.json"])
        self.assertEqual(list(english.items())[0], ("app.description", "Description"))
        self.assertEqual(english["tab.studio"], "en tab.studio")
        self.assertEqual(list(json.loads(files[f"{root}/extension.nls.zh-cn.json"]).items())[:2],
                         [("app.description", "描述"), ("tab.newTask", "中tab.newTask")])
        self.assertEqual(files[f"{root}/extension.nls.json"], files[f"{root}/extension.nls.en.json"])
        self.assertEqual(files[f"{root}/assets/logo.svg"], b"<svg>logo</svg>")
        self.assertEqual(files[f"{root}/workbench/studio/index.html"],
                         b'<html><head><script src="https://www.workbuddy.cn/wb.js"></script><title>x</title></head></html>')
        self.assertEqual(files[f"{root}/workbench/studio/main.js"], b"// <head>")

    def home_config(self, scenes, modes, default_mode=None, **changes):
        new_task = dict(self.CONFIG["host"]["buddy_app"]["new_task"], modes=modes,
                        default_mode=default_mode or modes[0], templates=[])
        return self.with_app(conversation={"mode": "m", "scenes": scenes}, new_task=dict(new_task, **changes))

    def test_every_scene_goes_to_the_one_mode_in_workbuddy_s_fields(self):
        scenes = {"b.s2": ["t3"], "a.s1": ["t1", "t2"], "b.s3": ["t4"]}
        out = self.export(self.home_config(scenes, ["a", "b"]), self.app_files(scenes, ["a", "b"]))
        root = "extensions/buddy-app-x"
        app = json.loads(out[f"{root}/extension.json"])["ui"]["browserApps"][0]
        self.assertEqual([tab["id"] for tab in app["tabs"]], ["home", "studio"])
        conversation = app["conversation"]
        self.assertEqual(conversation_problems(conversation), [])
        self.assertEqual(conversation["modes"]["defaultSelected"], "m")
        (mode,) = conversation["modes"]["items"]
        self.assertEqual(mode["modeId"], "m")
        # In the order listed, each with its group's prompt.
        self.assertEqual([(s["id"], s["systemPromptAppendFile"], [t["id"] for t in s["templates"]])
                          for s in mode["scenes"]],
                         [("b.s2", "./prompts/b.txt", ["t3"]), ("a.s1", "./prompts/a.txt", ["t1", "t2"]),
                          ("b.s3", "./prompts/b.txt", ["t4"])])
        named = [holder[field] for holder in [mode, *mode["scenes"]] for field in ("icon", "systemPromptAppendFile")]
        self.assertEqual([path for path in named if f"{root}/{path[2:]}" not in out], [])

    def test_the_home_has_a_mode_per_group_with_the_group_s_scenes_and_prompt(self):
        scenes = {"b.s2": ["t3"], "a.s1": ["t1", "t2"], "b.s3": ["t4"]}
        config = self.home_config(scenes, ["b", "a"], default_mode="a", templates=["a.s1.t2", "b.s3.t4"], guides=[
            {"id": "u", "mode": "b", "icon": "capsule-b-s2.svg"}, {"id": "v", "tab": "studio", "icon": "mode-a.svg"},
            {"id": "w", "tab": "home", "icon": "logo.svg"}])
        out = self.export(config, self.app_files(scenes, ["b", "a"], guides=["u", "v", "w"], **{
            "prompts/m.txt": "\ufeffmode prompt\n\n".encode(), "prompts/home.txt": b"\n home prompt \n"}))
        root = "extensions/buddy-app-x"
        app = json.loads(out[f"{root}/extension.json"])["ui"]["browserApps"][0]
        new_task = app["tabs"][0]["newTask"]
        self.assertEqual(new_task_problems(new_task), [])
        self.assertEqual(new_task["defaultModeId"], "a")
        # The modes in the order listed, each with its group's scenes in the chat's order, and no prompt of their own.
        self.assertEqual([(mode["id"], mode["icon"], mode["systemPromptAppendFile"],
                           [(scene["id"], scene["icon"], [t["id"] for t in scene["templates"]])
                            for scene in mode["scenes"]]) for mode in new_task["workModes"]],
                         [("b", "./assets/mode-b.svg", "./prompts/home-b.txt",
                           [("b.s2", "./assets/capsule-b-s2.svg", ["t3"]), ("b.s3", "./assets/capsule-b-s3.svg", ["t4"])]),
                          ("a", "./assets/mode-a.svg", "./prompts/home-a.txt",
                           [("a.s1", "./assets/capsule-a-s1.svg", ["t1", "t2"])])])
        self.assertEqual([scene for mode in new_task["workModes"] for scene in mode["scenes"]
                          if "systemPromptAppendFile" in scene], [])
        # Each trimmed as JavaScript does, U+FEFF too, and joined with a blank line.
        self.assertEqual(out[f"{root}/prompts/home-b.txt"], b"mode prompt\n\nhome prompt\n\nprompt b\n")
        self.assertEqual(out[f"{root}/prompts/home-a.txt"], b"mode prompt\n\nhome prompt\n\nprompt a\n")
        self.assertNotIn(f"{root}/prompts/home.txt", out)
        self.assertEqual(new_task["templates"], [
            {"id": "a.s1.t2", "title": "%home.scenes.a.s1.templates.t2.title%",
             "prompt": "%home.scenes.a.s1.templates.t2.prompt%"},
            {"id": "b.s3.t4", "title": "%home.scenes.b.s3.templates.t4.title%",
             "prompt": "%home.scenes.b.s3.templates.t4.prompt%"}])
        self.assertEqual(new_task["onboarding"], [{"id": "start", "guides": [
            {"title": "%home.guides.u.title%", "description": "%home.guides.u.description%", "target": "mode:b",
             "icon": "./assets/capsule-b-s2.svg"},
            {"title": "%home.guides.v.title%", "description": "%home.guides.v.description%",
             "target": "browserApp:buddy-app-x.app/studio", "icon": "./assets/mode-a.svg"},
            {"title": "%home.guides.w.title%", "description": "%home.guides.w.description%",
             "target": "browserApp:buddy-app-x.app/home", "icon": "./assets/logo.svg"}]}])

    def test_the_language_picks_the_fallback_texts(self):
        files = self.export(self.with_app(language="zh"))
        self.assertEqual(files["extensions/buddy-app-x/extension.nls.json"],
                         files["extensions/buddy-app-x/extension.nls.zh-cn.json"])

    def test_refusals(self):
        zh = {k: f"中{k}" for k in self.KEYS}
        csp = self.CONFIG["host"]["buddy_app"]["csp"]
        cases = {
            "needs host.buddy_app": (dict(self.CONFIG, host={"ui_cards": True}), None),
            "no text for home.modes.m.title": (None, self.files(**{"locales/zh-CN.json": json.dumps(
                {k: v for k, v in zh.items() if k != "home.modes.m.title"}).encode()})),
            "no use for home.extra": (None, self.files(**{"locales/en.json": json.dumps(
                dict({k: "x" for k in self.KEYS}, **{"home.extra": "x"})).encode()})),
            "the description is config's": (None, self.files(**{"locales/zh-CN.json": json.dumps(
                dict(zh, **{"app.description": "x"})).encode()})),
            "empty texts for tab.studio": (None, self.files(**{"locales/zh-CN.json": json.dumps(
                dict(zh, **{"tab.studio": " "})).encode()})),
            "lacks assets/capsule-g-s.svg": (None, self.files(**{"assets/capsule-g-s.svg": None})),
            "holds assets/old.svg, which no scene or mode names": (None, self.files(**{"assets/old.svg": b"x"})),
            "holds assets/mode-m.svg, which no scene or mode names": (None, self.files(**{"assets/mode-m.svg": b"x"})),
            "lacks prompts/m.txt": (None, self.files(**{"prompts/m.txt": None})),
            "lacks prompts/g.txt": (None, self.files(**{"prompts/g.txt": None})),
            "prompts/m.txt is empty": (None, self.files(**{"prompts/m.txt": b" \n"})),
            "no place for: notes.md": (None, self.files(**{"notes.md": b"x"})),
            "no place for: locales/fr.json": (None, self.files(**{"locales/fr.json": b"{}"})),
            "would replace the app's icon": (None, self.files(**{"assets/logo.svg": b"x"})),
            "'s' is not <group>.<scene>": (self.with_app(conversation={"mode": "m", "scenes": {"s": ["t"]}}), None),
            "'g.s.x' is not <group>.<scene>": (
                self.with_app(conversation={"mode": "m", "scenes": {"g.s.x": ["t"]}}), None),
            "'m.s' is in a group named as the mode": (
                self.with_app(conversation={"mode": "m", "scenes": {"m.s": ["t"]}}), None),
            "lacks prompts/home.txt": (None, self.files(**{"prompts/home.txt": None})),
            "prompts/home.txt is empty": (None, self.files(**{"prompts/home.txt": b"\n"})),
            "lacks assets/mode-g.svg": (None, self.files(**{"assets/mode-g.svg": None})),
            "no text for home.guides.u.description": (None, self.files(**{"locales/en.json": json.dumps(
                {k: "x" for k in self.KEYS if k != "home.guides.u.description"}).encode()})),
            "new_task.modes: 'x' is no group of conversation.scenes": (self.with_home(modes=["g", "x"]), None),
            "new_task.modes leaves out the scenes of g": (self.with_home(modes=[]), None),
            "new_task.default_mode 'x' is not one of its modes": (self.with_home(default_mode="x"), None),
            "new_task.templates: 'g.s.x' is no <scene>.<template> of conversation.scenes": (
                self.with_home(templates=["g.s.x"]), None),
            "new_task.templates: 'g.z.t' is no <scene>.<template>": (self.with_home(templates=["g.z.t"]), None),
            "new_task.guides: two guides are named 'u'": (self.with_home(guides=[
                {"id": "u", "tab": "studio", "icon": "logo.svg"}, {"id": "u", "mode": "g", "icon": "logo.svg"}]), None),
            "new_task.guides: 'u' needs a mode or a tab to go to, one of the two(?# both)": (self.with_home(guides=[
                {"id": "u", "tab": "studio", "mode": "g", "icon": "logo.svg"}]), None),
            "new_task.guides: 'u' needs a mode or a tab to go to, one of the two(?# neither)": (self.with_home(guides=[
                {"id": "u", "icon": "logo.svg"}]), None),
            "new_task.guides: 'u' goes to 'x', no home mode": (self.with_home(guides=[
                {"id": "u", "mode": "x", "icon": "logo.svg"}]), None),
            "new_task.guides: 'u' goes to 'settings', no tab": (self.with_home(guides=[
                {"id": "u", "tab": "settings", "icon": "logo.svg"}]), None),
            "new_task.guides: 'u' shows 'mode-m.svg', which the package does not hold in assets/": (
                self.with_home(guides=[{"id": "u", "tab": "studio", "icon": "mode-m.svg"}]), None),
            "conversation.mode: 'home' would take the home's prompts/home.txt": (
                self.with_app(conversation={"mode": "home", "scenes": {"g.s": ["t"]}}), None),
            "conversation.scenes: 'home.s' is in a group whose prompt would be the home's prompts/home.txt": (
                self.with_app(conversation={"mode": "m", "scenes": {"home.s": ["t"]}}), None),
            "base/app/prompts/home-g.txt has the name of the prompt the exporter joins for a home mode": (
                self.home_config({"g.s": ["t"], "home-g.s": ["t"]}, ["g", "home-g"]),
                self.app_files({"g.s": ["t"], "home-g.s": ["t"]}, ["g", "home-g"])),
            "prompts/m.txt, prompts/home.txt, prompts/g.txt hold 16001 characters joined for prompts/home-g.txt,"
            " more than 16000": (None, self.files(**{
                "prompts/m.txt": ("字" * 8_000).encode(), "prompts/home.txt": ("字" * 4_000).encode(),
                "prompts/g.txt": ("字" * 3_997).encode()})),
            "does not allow the studio UI's https://cdn.example": (
                self.with_app(csp=dict(csp, script_domains=["https://other.example"])), None),
            "which the exporter adds for wb.js": (
                self.with_app(csp=dict(csp, script_domains=["https://cdn.example", "https://www.workbuddy.cn"])), None),
            # The mode's prompt, the two characters that join them, and the scene's.
            "prompts/m.txt and prompts/g.txt hold 16001 characters together, more than 16000": (None, self.files(**{
                "prompts/m.txt": ("字" * 8_000).encode(), "prompts/g.txt": ("字" * 7_999).encode()})),
            # 16,000 code points, but the emoji is two UTF-16 code units.
            "prompts/m.txt and prompts/g.txt hold 16001 characters together, more than 16000 \\(UTF-16": (
                None, self.files(**{"prompts/m.txt": ("字" * 7_998 + "😀").encode(),
                                    "prompts/g.txt": ("字" * 7_999).encode()})),
            "prompts/m.txt and prompts/g.txt hold 16003 characters together(?# one file alone is over)": (
                None, self.files(**{"prompts/m.txt": ("字" * 16_000).encode(), "prompts/g.txt": b"x"})),
            # JavaScript's trim() leaves U+0085 and U+001F, which str.strip() would take.
            "prompts/m.txt and prompts/g.txt hold 16001 characters together(?# U+0085 stays)": (
                None, self.files(**{"prompts/m.txt": ("字" * 8_000 + "\u0085").encode(),
                                    "prompts/g.txt": ("字" * 7_998).encode()})),
            "prompts/m.txt and prompts/g.txt hold 16001 characters together(?# U+001F stays)": (
                None, self.files(**{"prompts/m.txt": ("字" * 8_000).encode(),
                                    "prompts/g.txt": ("\u001f" + "字" * 7_998).encode()})),
            "has no app.html, the page that loads the studio UI": (None, self.files(**{"shell/app.html": None})),
            "shell/app.html loads host.buddy_app.studio_url in no module script(?# only main.js names it)": (None, self.files(**{
                "shell/app.html": b"<head></head>", "shell/main.js": self.STUDIO.encode()})),
            "in no module script(?# only a comment names it)": (None, self.files(**{
                "shell/app.html": f'<head></head><!-- <script type="module" src="{self.STUDIO}"> -->'.encode()})),
            "in no module script(?# a classic script loads it)": (None, self.files(**{
                "shell/app.html": f'<head></head><script src="{self.STUDIO}"></script>'.encode()})),
            "in no module script(?# only a template holds it)": (None, self.files(**{
                "shell/app.html": f'<head></head><template><script type="module" src="{self.STUDIO}"></script>'
                                  f'</template>'.encode()})),
            "in no module script(?# only a noscript holds it)": (None, self.files(**{
                "shell/app.html": f'<head></head><noscript><script type="module" src="{self.STUDIO}"></script>'
                                  f'</noscript>'.encode()})),
            "has no index.html": (None, self.files(**{"shell/index.html": None})),
            "needs one <head>": (None, self.files(**{"shell/index.html": b"<html></html>"})),
            "loads wb.js itself": (None, self.files(**{
                "shell/index.html": b'<head><script src="https://www.workbuddy.cn/wb.js"></script></head>'})),
        }
        for message, (config, files) in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.export(config, files)

    def test_the_prompts_may_fill_the_limit_joined(self):
        # Every group is a home mode, so the chat's mode prompt and a group's, which WorkBuddy joins in the chat
        # beside the studio, are also joined with the home's between them, which is the longer of the two.
        # WorkBuddy trims each before it joins them, and so does the build, so white space at their ends does not
        # count: what JavaScript's trim() takes, U+FEFF among it, which str.strip() would leave.
        for mode, home, scene in [("字" * 8_000, "字", "字" * 7_995), ("字" * 7_998 + "😀", "字", "字" * 7_995),
                                  ("字" * 8_000 + "\n\n", "\n 字 \n", "\n " + "字" * 7_995 + "\n"),
                                  ("\ufeff" + "字" * 8_000 + "\u3000", "\u2028字\ufeff",
                                   "\u2028" + "字" * 7_995 + "\ufeff")]:
            with self.subTest(code_points=len(mode) + len(home) + len(scene)):
                files = self.export(files=self.files(**{"prompts/m.txt": mode.encode(),
                                                        "prompts/home.txt": home.encode(),
                                                        "prompts/g.txt": scene.encode()}))
                self.assertEqual(files["extensions/buddy-app-x/prompts/m.txt"].decode(), mode)
                self.assertEqual(files["extensions/buddy-app-x/prompts/g.txt"].decode(), scene)
                joined = files["extensions/buddy-app-x/prompts/home-g.txt"].decode()
                self.assertEqual(joined, mode.strip("\ufeff\u3000\n") + "\n\n字\n\n" + scene.strip("\ufeff\u2028\n ") + "\n")

    def test_a_module_script_after_a_template_still_counts(self):
        page = f'<head></head><template><script type="module" src="./x.js"></script></template>' \
               f'<script type="module" src="{self.STUDIO}"></script>'
        self.export(files=self.files(**{"shell/app.html": page.encode()}))

    def test_it_ships_no_skill(self):
        from exporters import buddy_app
        with self.assertRaisesRegex(ValueError, "ships no skill"):
            buddy_app.export(self.CONFIG, {"icon": b"", "buddy_app": self.files(), "skill": "text"})


class ZipTest(unittest.TestCase):
    FILES = {"mcp.json": b"{}\n", "skills/meshy-skill/SKILL.md": b"skill\n", "connector-meta.json": b"{}\n"}

    def test_the_same_files_zip_to_the_same_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp, "a.zip"), Path(tmp, "b.zip")
            build.write_zip(self.FILES, first)
            build.write_zip(dict(reversed(list(self.FILES.items()))), second)
            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_entries_are_sorted_with_their_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "a.zip")
            build.write_zip(self.FILES, path)
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(archive.namelist(), ["connector-meta.json", "mcp.json", "skills/",
                                                      "skills/meshy-skill/", "skills/meshy-skill/SKILL.md"])
                self.assertEqual({i.filename: i.external_attr >> 16 for i in archive.infolist()}["mcp.json"],
                                 0o100644)


if __name__ == "__main__":
    unittest.main()
