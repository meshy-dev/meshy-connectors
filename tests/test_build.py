import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build  # noqa: E402
import cli_skills  # noqa: E402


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
