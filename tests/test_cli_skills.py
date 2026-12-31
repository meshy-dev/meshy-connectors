import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build  # noqa: E402
import cli_skills  # noqa: E402

SKILL_MD = """---
name: skill-a
description: Makes things.
---

# Skill A

Read [setup](references/setup.md) and [tools](references/tools.md).

## How to run it

Call `make_thing` with `size`; a result's `task_type` says what it made.

## CLI

Run `npm install -g meshy-cli@1.2.3`, or check with `npm view meshy-cli@1 version`.
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Tree:
    """A vendored release and a hosted tools list in a temp folder."""

    def __init__(self, tmp):
        self.base, self.vendor = Path(tmp, "base"), Path(tmp, "vendor")
        self.vendored = {
            "skills/skill-a/SKILL.md": SKILL_MD.replace("meshy-cli@1.2.3", "meshy-cli@1").encode(),
            "skills/skill-a/references/setup.md": b"npm install -g meshy-cli@1\n",
            "skills/skill-a/references/tools.md": b"Use `make_thing`.\n",
            "skills/skill-a/references/other-host.md": b"Only for another host.\n",
        }
        self.spec = {
            "vendor": "upstream",
            "names": ["skill-a"],
            "omit": ["references/other-host.md"],
            "patches": [{"file": "SKILL.md", "old": "-g meshy-cli@1`", "new": "-g meshy-cli@1.2.3`"},
                        {"file": "references/setup.md", "old": "meshy-cli@1\n", "new": "meshy-cli@1.2.3\n"}],
            "hosted_tools": {"list": "tools.json", "other_words": ["task_type"]},
        }

    def write(self):
        for path, data in self.vendored.items():
            self._put(self.vendor / "upstream" / path, data)
        lock = {"repo": "o/r", "tag": "v1", "commit": "0" * 40, "paths": ["skills/skill-a"],
                "files": {p: sha(d) for p, d in self.vendored.items()}}
        self._put(self.vendor / "upstream.json", json.dumps(lock).encode())
        self._put(self.base / "tools.json", json.dumps({"tools": {"make_thing": ["size"]}}).encode())
        return self

    def assemble(self):
        return cli_skills.assemble(self.spec, base=self.base, vendor=self.vendor)

    @staticmethod
    def _put(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class AssembleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tree = Tree(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_the_vendored_files_with_omit_and_patches(self):
        skills = self.tree.write().assemble()
        self.assertEqual(skills["skill-a"], {
            "SKILL.md": SKILL_MD.encode(),
            "references/setup.md": b"npm install -g meshy-cli@1.2.3\n",
            "references/tools.md": b"Use `make_thing`.\n",
        })

    def test_a_hand_edited_vendored_file_fails(self):
        self.tree.write()
        (self.tree.vendor / "upstream/skills/skill-a/references/setup.md").write_bytes(b"edited\n")
        with self.assertRaisesRegex(ValueError, "setup.md differs from v1"):
            self.tree.assemble()

    def test_a_vendored_file_missing_from_the_lock_fails(self):
        self.tree.write()
        Tree._put(self.tree.vendor / "upstream/skills/skill-a/extra.md", b"x")
        with self.assertRaisesRegex(ValueError, "extra.md is not in vendor/upstream.json"):
            self.tree.assemble()

    def test_a_patch_must_match_exactly_once(self):
        for text, count in (("nothing here\n", 0), ("meshy-cli@1\nmeshy-cli@1\n", 2)):
            with self.subTest(count=count):
                self.tree.vendored["skills/skill-a/references/setup.md"] = text.encode()
                with self.assertRaisesRegex(ValueError, f"{count} times, not once"):
                    self.tree.write().assemble()

    def test_a_patch_for_a_file_no_skill_has_fails(self):
        self.tree.spec["patches"][0]["file"] = "references/missing.md"
        with self.assertRaisesRegex(ValueError, "no skill has a vendored references/missing.md"):
            self.tree.write().assemble()

    def test_an_omitted_file_must_exist(self):
        self.tree.spec["omit"].append("references/missing.md")
        with self.assertRaisesRegex(ValueError, "omit: no skill has a vendored references/missing.md"):
            self.tree.write().assemble()

    def test_an_omitted_file_takes_no_patch(self):
        self.tree.spec["patches"].append({"file": "references/other-host.md", "old": "another", "new": "one"})
        with self.assertRaisesRegex(ValueError, "patch: no skill has a vendored references/other-host.md"):
            self.tree.write().assemble()

    def test_the_tools_reference_names_only_hosted_tools(self):
        self.tree.vendored["skills/skill-a/references/tools.md"] = b"Use `make_other_thing`.\n"
        with self.assertRaisesRegex(ValueError, "`make_other_thing` is not a hosted tool"):
            self.tree.write().assemble()


class UnknownWordsTest(unittest.TestCase):
    KNOWN = {"make_thing", "size_m", "task_type"}

    def words(self, text):
        return [re.match(r"`(\w+)`", problem).group(1) for problem in cli_skills.unknown_words(text, self.KNOWN)]

    def test_every_snake_case_word_counts_however_it_is_written(self):
        for text in ("`other_thing`", "`other_thing: true`", "`other_thing(size_m)`", "`make_thing.other_thing`",
                     "`task_type=other_thing`", "call other_thing next", "用other_thing生成"):
            with self.subTest(text=text):
                self.assertEqual(self.words(text), ["other_thing"])

    def test_known_words_and_other_shapes_pass(self):
        self.assertEqual(self.words("`make_thing(size_m: 2)`, `RESULT_UNKNOWN`, `--input-task-id`, MESHY_API_KEY, `size`"), [])

    def test_fenced_code_is_left_out_and_the_text_after_it_is_not(self):
        fenced = "   ```bash\n   meshy x --jq .cli_field\n   ```\n"
        self.assertEqual(self.words(fenced), [])
        self.assertEqual(self.words(fenced + "then `other_thing`\n" + fenced), ["other_thing"])


class CheckSkillTest(unittest.TestCase):
    KNOWN = {"make_thing", "size", "task_type"}

    def problems(self, skill_md=SKILL_MD, **extra):
        files = {"SKILL.md": skill_md.encode(), "references/setup.md": b"setup\n", "references/tools.md": b"tools\n",
                 **{k: v.encode() for k, v in extra.items()}}
        return cli_skills.check_skill("skill-a", files, self.KNOWN)

    def test_the_example_passes(self):
        self.assertEqual(self.problems(), [])

    def test_frontmatter(self):
        self.assertIn("frontmatter name is 'skill-b'", self.problems(SKILL_MD.replace("name: skill-a", "name: skill-b"))[0])
        self.assertIn("description needs", self.problems(SKILL_MD.replace("description: Makes things.\n", ""))[0])

    def test_a_link_must_stay_inside_the_skill(self):
        problems = self.problems(SKILL_MD + "See [the repo](../../README.md) and [gone](references/gone.md).\n")
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("does not resolve inside the skill" in p for p in problems))

    def test_every_reference_is_linked_from_skill_md(self):
        self.assertEqual(self.problems(**{"references/orphan.md": "x\n"}),
                         ["skill-a/references/orphan.md is not linked from SKILL.md"])

    def test_meshy_cli_installs_name_an_exact_version(self):
        self.assertEqual(self.problems(**{"references/setup.md": "npm view meshy-cli@1 version; meshy-cli@VERSION\n"}), [])
        for install in ("npm install -g meshy-cli@1", "npx meshy-cli@1.1", "meshy-cli@latest"):
            with self.subTest(install=install):
                self.assertEqual(self.problems(**{"references/setup.md": install + "\n"}),
                                 ["skill-a/references/setup.md: installs meshy-cli without an exact version"])

    def test_tool_words_count_only_in_the_routing_section_of_skill_md(self):
        outside = SKILL_MD.replace("Run `npm", "Run `cli_only_flag` and `npm")
        self.assertEqual(self.problems(outside), [])
        inside = SKILL_MD.replace("Call `make_thing`", "Call `make_other_thing`")
        self.assertEqual(self.problems(inside), ["skill-a/SKILL.md: `make_other_thing` is not a hosted tool, "
                                                 "parameter or known result word"])

    def test_skill_md_needs_its_routing_section(self):
        self.assertIn("no '## How to run it' section", self.problems(SKILL_MD.replace("## How to run it", "## Routing"))[0])

    def test_a_skill_needs_the_tools_reference(self):
        files = {"SKILL.md": SKILL_MD.replace(" and [tools](references/tools.md)", "").encode(),
                 "references/setup.md": b"setup\n"}
        self.assertEqual(cli_skills.check_skill("skill-a", files, self.KNOWN), ["skill-a/ has no references/tools.md"])


class ShippedSkillsTest(unittest.TestCase):
    def test_the_openai_target_ships_both_skills_with_one_cli_version(self):
        config = build.render("openai-ai").config
        skills = cli_skills.assemble(config["cli_skills"])
        self.assertEqual(sorted(skills), ["meshy-3d-generation", "meshy-3d-printing"])
        versions = set()
        for name, files in skills.items():
            with self.subTest(skill=name):
                self.assertNotIn("references/hosts/deepseek-harness.md", files)
                self.assertNotIn("requires", cli_skills.frontmatter(files["SKILL.md"].decode()))
                for path, data in files.items():
                    self.assertNotIn(b"DSH_MESHY", data, path)
                    self.assertNotRegex(data.decode(), r"\b(Free|Pro|Studio|Enterprise|Premium)\s+(plan|team|account|and Enterprise)", path)
                    versions.update(re.findall(r"(?:meshy-cli@|install )(\d+\.\d+\.\d+)", data.decode()))
        self.assertEqual(versions, {"1.2.0"})

    def test_openai_tools_guard_website_billing_lod_fingers_and_existing_rig_height(self):
        config = build.render("openai-ai").config
        skills = cli_skills.assemble(config["cli_skills"])
        for name, files in skills.items():
            tools_md = re.sub(r"\s+", " ", files["references/tools.md"].decode())
            with self.subTest(skill=name):
                # Item 1: website model not_found cannot verify CLI billing identity before paid --model-url steps.
                self.assertIn("meshy auth status --format json", tools_md)
                self.assertIn("Never use `--show-token`", tools_md)
                self.assertIn("that is no sign of another account", tools_md)
                self.assertIn("confirm the CLI billing account with them before any paid step on its saved file", tools_md)
                # Item 2: include_fingers is rejected on quad meshes; do not silently drop or auto-charge.
                self.assertIn("refuses `include_fingers` on a quad mesh", tools_md)
                self.assertIn("do not silently drop `include_fingers`", tools_md)
                # Item 3: do not claim fresh generation produces another LOD level of an existing model.
                self.assertNotIn("only a new generation with its own `target_polycount` gives another level", tools_md)
                self.assertNotIn("make each level with a create of its own", tools_md)
                self.assertNotIn("never generate it again, unless", tools_md)
                self.assertIn("never generate it again as an LOD", tools_md)
                self.assertIn("makes a different asset, not an LOD of this model", tools_md)
                self.assertIn("start it only when the user explicitly agrees", tools_md)
                # Item 4: preserve existing character size unless height change is requested.
                self.assertNotIn("Do so although the parameter's description says to leave it out", tools_md)
                self.assertIn("Leave `height_meters` out when only rigging an existing character", tools_md)
                # Item 5: no purchase link, not even one a tool's result gives.
                self.assertIn("or give a purchase or pricing link, even when a tool's text or a hint of the CLI does", tools_md)

    def test_the_openai_skills_charge_no_print_step_the_printer_cannot_use(self):
        config = build.render("openai-ai").config
        skills = cli_skills.assemble(config["cli_skills"])
        for name, files in skills.items():
            tools_md = re.sub(r"\s+", " ", files["references/tools.md"].decode())
            with self.subTest(skill=name):
                self.assertIn("a resin or full-color printer takes neither the repair in step 3 nor the 3MF in step 6", tools_md)
                self.assertIn("A printer that prints one color, as a resin or a single-material FDM one does, makes "
                              "no color print: say so before the first create, and offer a one-color print, planned "
                              "and quoted as one", tools_md)
                self.assertIn("A printer the user has not named counts as FDM, and for a color print as a "
                              "multi-material one", tools_md)
                self.assertIn("For a resin or full-color printer this check does not hold: say so, do not pay "
                              "for a repair on its verdict, and go on with the model as it is", tools_md)
                self.assertIn("For an FDM printer, an `error` or `unknown` in it", tools_md)
                self.assertIn("**Color print on a multi-material FDM printer only,** never for a full-color printer", tools_md)
                self.assertIn("for a resin or full-color one, first take the `credits` of every step the job skips, "
                              "times `quantity`, off each total that counts it: `multi_color_print` off both, "
                              "and off `max_total_credits` alone the repair and a `texture_model` whose "
                              "`only_if` is that repair", tools_md)


if __name__ == "__main__":
    unittest.main()
