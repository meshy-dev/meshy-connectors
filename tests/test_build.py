import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build  # noqa: E402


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

    def test_the_claude_connector_names_the_tools_the_server_gives_claude(self):
        # The hosted list holds every tool; the card tools go only to hosts that show Meshy's cards.
        hosted = set(json.loads((build.BASE / "hosted-tools" / "mcp.meshy.ai.json").read_text())["tools"])
        cards = {"app_image_to_3d", "app_image_to_image", "open_meshy_studio", "show_model"}
        tools = build.render("claude-connector-ai").config["host"]["claude"]["connector"]["tools"]
        self.assertEqual(set(tools["read_only"]) | set(tools["write"]), hosted - cards)

    def test_the_claude_plugin_ships_the_skills_the_openai_package_ships(self):
        claude, openai = build.render("claude-plugin-ai"), build.render("openai-ai")
        self.assertEqual(claude.config["cli_skills"], openai.config["cli_skills"])
        added = ("/agents/openai.yaml", "/assets/meshy-composer-icon.svg")
        self.assertEqual({p: d for p, d in claude.files.items() if p.startswith("skills/")},
                         {p: d for p, d in openai.files.items() if p.startswith("skills/") and not p.endswith(added)})

    def test_both_claude_listings_name_one_server(self):
        sheet = build.render("claude-connector-ai").files["submission.md"].decode()
        servers = json.loads(build.render("claude-plugin-ai").files[".mcp.json"])
        url = servers["mcpServers"]["meshy"]["url"]
        self.assertEqual(url, "https://mcp.meshy.ai/mcp")
        self.assertIn(f"- Server URL: `{url}`", sheet)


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


class ClaudeExporterTest(unittest.TestCase):
    # Every value differs from every other, so a field taken from the wrong one shows.
    CLAUDE = {
        "company": {"name": "Company", "website_url": "https://company.example"},
        "documentation_url": "https://docs.example", "privacy_policy_url": "https://privacy.example",
        "support_contact": "help@support.example",
        "connector": {
            "description": "Long line one.\n\nLong line two.", "categories": ["Category A", "Category B"],
            "use_cases": ["Case one", "Case two"], "requirements": "An account.", "access": "read-write",
            "auth": {"requirement": "always", "oauth_client": "cimd"},
            "data": {"api": "own", "personal_health_data": False, "sponsored_content": True},
            "tools": {"read_only": ["get_thing"], "write": ["make_thing", "drop_thing"]}},
        "plugin": {"author_url": "https://author.example", "homepage": "https://home.example",
                   "repository": "https://repo.example", "license": "MIT", "keywords": ["keyword"]},
    }
    CONFIG = {
        "id": "meshy-x", "version": "1.2.3", "published": False, "author": "Author",
        "display_name": {"zh": "名字", "en": "Name"},
        "description": {"zh": "描述", "en": "One line."},
        "examples": {"zh": ["例子"], "en": ["Prompt one", "Prompt two", "Prompt three"]},
        "mcp": {"url": "https://mcp.example/mcp", "transport": "streamable-http", "auth": "oauth",
                "timeout_ms": 1500, "server_key": "meshy-key"},
        "assets": {"icon": "assets/icon.png"},
        "host": {"ui_cards": False, "claude": CLAUDE},
    }
    SOURCES = {"icon": b"png", "cli_skills": {"skill-a": {"SKILL.md": b"skill", "references/x.md": b"x"}}}

    def with_connector(self, **changes):
        claude = dict(self.CLAUDE, connector=dict(self.CLAUDE["connector"], **changes))
        return dict(self.CONFIG, host={"ui_cards": False, "claude": claude})

    def test_the_sheet_holds_every_portal_field(self):
        from exporters import claude
        files = claude.export_connector(self.CONFIG, self.SOURCES)
        self.assertEqual(sorted(files), ["icon.png", "submission.md"])
        self.assertEqual(files["icon.png"], b"png")
        sheet = files["submission.md"].decode()
        for line in (
            "Built from `meshy-x` 1.2.3.",
            "- Server URL: `https://mcp.example/mcp`",
            "It should show these 3:",
            "- Read (1): `get_thing`",
            "- Write (2): `make_thing`, `drop_thing`",
            "- Server name: `Name`",
            "- URL slug: `meshy-x` (permanent once published)",
            "  ```text\n  One line.\n  ```",
            "  ```text\n  Long line one.\n\n  Long line two.\n  ```",
            "- Categories: Category A, Category B (pick the portal's closest)",
            "- Documentation URL: https://docs.example",
            "- Privacy policy URL: https://privacy.example",
            "- Support contact: help@support.example",
            "- Icon: `icon.png`, beside this file",
            "  - Case one\n  - Case two",
            "- What users need before connecting: An account.",
            "- Reads or writes: Reads and writes data",
            "- Company name: Company",
            "- Website: https://company.example",
            "- Authentication requirement: Always required",
            "- Authentication method: OAuth sign-in",
            "- OAuth client: none to enter.",
            "- The underlying API is: Your own",
            "- Handles personal health data: No",
            "- Handles sponsored content: Yes",
            "1. Prompt one\n2. Prompt two\n3. Prompt three",
        ):
            with self.subTest(line):
                self.assertIn(line, sheet)
        steps = [line for line in sheet.split("\n") if line.startswith("## ")]
        self.assertEqual(steps, ["## 1. Connection", "## 2. Tools", "## 3. Listing", "## 4. Use cases", "## 5. Company",
                                 "## 6. Authentication", "## 7. Data handling", "## 8. Test & launch",
                                 "## 9. Compliance", "## 10. Review and submit", "## Example prompts"])

    def test_the_sheet_follows_the_choices(self):
        from exporters import claude
        config = self.with_connector(access="read-only", auth={"requirement": "on-demand", "oauth_client": "cimd"},
                                     data={"api": "partner", "personal_health_data": True, "sponsored_content": False})
        sheet = claude.export_connector(config, self.SOURCES)["submission.md"].decode()
        for line in ("- Reads or writes: Reads data", "- Authentication requirement: Required when the server asks",
                     "- The underlying API is: Proxied from a partner with permission",
                     "- Handles personal health data: Yes", "- Handles sponsored content: No"):
            with self.subTest(line):
                self.assertIn(line, sheet)

    def test_the_connector_refusals(self):
        from exporters import claude
        tools = self.CLAUDE["connector"]["tools"]
        cases = {
            "needs host.claude": dict(self.CONFIG, host={"ui_cards": False}),
            "display_name.en is over 100": dict(self.CONFIG, display_name={"zh": "名", "en": "N" * 101}),
            "201 characters, over 200": dict(self.CONFIG, description={"zh": "描", "en": "d" * 201}),
            "2001 characters, over 2000": self.with_connector(description="d" * 2001),
            "at least 3 different prompts": dict(self.CONFIG, examples={"zh": ["例"], "en": ["a", "b", "b"]}),
            "examples.en: the directory asks for at least 3": dict(self.CONFIG, examples={"zh": ["例"], "en": ["a", "b"]}),
            "names a tool twice": self.with_connector(tools=dict(tools, write=["get_thing"])),
            "tool names over 64 characters: " + "t" * 65: self.with_connector(tools=dict(tools, write=["t" * 65])),
        }
        for message, config in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                claude.export_connector(config, self.SOURCES)

    def test_the_plugin_files_land_where_claude_reads_them(self):
        from exporters import claude
        files = claude.export_plugin(self.CONFIG, self.SOURCES)
        self.assertEqual(json.loads(files[".claude-plugin/plugin.json"]), {
            "name": "meshy-x", "displayName": "Name", "version": "1.2.3", "description": "One line.",
            "author": {"name": "Author", "url": "https://author.example"}, "homepage": "https://home.example",
            "repository": "https://repo.example", "license": "MIT", "keywords": ["keyword"],
            "privacyPolicyUrl": "https://privacy.example", "icon": "./assets/icon.png"})
        self.assertEqual(json.loads(files[".mcp.json"]),
                         {"mcpServers": {"meshy-key": {"type": "http", "url": "https://mcp.example/mcp"}}})
        self.assertEqual(sorted(files), [".claude-plugin/plugin.json", ".mcp.json", "assets/icon.png",
                                         "skills/skill-a/SKILL.md", "skills/skill-a/references/x.md"])
        self.assertEqual(files["skills/skill-a/references/x.md"], b"x")
        self.assertEqual(files["assets/icon.png"], b"png")

    def test_the_plugin_refusals(self):
        from exporters import claude
        cases = {
            "needs host.claude": (dict(self.CONFIG, host={"ui_cards": False}), None),
            "needs cli_skills": (None, {"icon": b""}),
            "'Meshy' is not a Claude plugin name": (dict(self.CONFIG, id="Meshy"), None),
            "'mcp' is not a Claude plugin name": (dict(self.CONFIG, id="mcp"), None),
            "is not a Claude plugin name": (dict(self.CONFIG, id="m" * 65), None),
            "a PNG or JPEG image, not assets/icon.svg": (dict(self.CONFIG, assets={"icon": "assets/icon.svg"}), None),
        }
        for message, (config, sources) in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                claude.export_plugin(config or self.CONFIG, sources or self.SOURCES)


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
