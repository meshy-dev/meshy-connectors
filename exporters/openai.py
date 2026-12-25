"""OpenAI plugin directory package (ChatGPT and Codex): plugin.json, mcp.json, the CLI skills and the icons.

plugin.json and mcp.json follow the portable plugin manifest (agent-plugins.org
1.0.0) with OpenAI's com.openai extension; each skill's agents/openai.yaml is
the name and starter prompt the host shows, and the MCP server the skill uses.
The length and count limits here and in host.openai's schema are those of
OpenAI's plugin manifest, 2026-11. The directory takes no plugin that sells or
links a plan, so a package whose text holds one of COMMERCE is refused. The package never sets
requires_local_executor: that marks the whole plugin Desktop only.
"""

import json

SCHEMA = "https://agent-plugins.org/schemas/1.0.0"
MAX_DISPLAY_NAME = 30
MAX_DEVELOPER_NAME = 80
MAX_PROMPTS = 3
MAX_PROMPT = 128
# Compared in lower case with the text of every file in the package.
COMMERCE = ("/pricing", "/settings/subscription", "paid plan")
# One icon is the listing's logo, its composer icon and every skill's icon.
SKILL_ICON = "assets/meshy-composer-icon.svg"
# OpenAI spells the transport its own way in agents/openai.yaml.
SKILL_TRANSPORTS = {"streamable-http": "streamable_http"}


def export(config, sources):
    openai = config["host"].get("openai")
    if openai is None:
        raise ValueError("the openai exporter needs host.openai (layers/host/openai.yaml)")
    if "cli_skills" not in sources:
        raise ValueError("the openai exporter ships the CLI skills: it needs cli_skills")
    if "license" not in sources:
        raise ValueError("the openai exporter needs assets.license")
    display_name, prompts = config["display_name"]["en"], config["examples"]["en"]
    if len(display_name) > MAX_DISPLAY_NAME:
        raise ValueError(f"display_name.en is over {MAX_DISPLAY_NAME} characters")
    if len(config["author"]) > MAX_DEVELOPER_NAME:
        raise ValueError(f"author is over {MAX_DEVELOPER_NAME} characters")
    if len(prompts) > MAX_PROMPTS or len(set(prompts)) != len(prompts) or any(len(p) > MAX_PROMPT for p in prompts):
        raise ValueError(f"examples.en: at most {MAX_PROMPTS} different prompts of at most {MAX_PROMPT} characters")
    if set(openai["skills"]) != set(sources["cli_skills"]):
        raise ValueError(f"host.openai.skills names {sorted(openai['skills'])}, cli_skills ships {sorted(sources['cli_skills'])}")
    for name, skill in openai["skills"].items():
        if f"${name}" not in skill["default_prompt"]:
            raise ValueError(f"host.openai.skills.{name}.default_prompt does not name ${name}")

    files = {
        "plugin.json": _json(_manifest(config, openai)),
        "mcp.json": _json(_servers(config, openai)),
        "LICENSE": sources["license"],
        "assets/logo.svg": sources["icon"],
        "assets/composer-icon.svg": sources["icon"],
    }
    for name, skill_files in sources["cli_skills"].items():
        folder = f"skills/{name}"
        for path, data in skill_files.items():
            files[f"{folder}/{path}"] = data
        files[f"{folder}/agents/openai.yaml"] = _skill_yaml(config, openai, openai["skills"][name])
        files[f"{folder}/{SKILL_ICON}"] = sources["icon"]
    selling = [f"{path} holds {words!r}" for path, data in sorted(files.items())
               for words in COMMERCE if words in data.decode(errors="ignore").lower()]
    if selling:
        raise ValueError("no plan to buy or pricing link goes into an OpenAI package:\n  " + "\n  ".join(selling))
    return files


def _manifest(config, openai):
    review = openai["review"]
    return {
        "$schema": f"{SCHEMA}/plugin.schema.json",
        "name": config["id"],
        "version": config["version"],
        "description": config["description"]["en"],
        "author": {"name": config["author"], "url": openai["website_url"]},
        "homepage": openai["website_url"],
        "license": openai["license"],
        "keywords": openai["keywords"],
        "extensions": {
            "com.openai": {
                "interface": {
                    "displayName": config["display_name"]["en"],
                    "shortDescription": openai["short_description"],
                    "longDescription": openai["long_description"],
                    "developerName": config["author"],
                    "category": openai["category"],
                    "capabilities": openai["capabilities"],
                    "websiteURL": openai["website_url"],
                    "supportURL": openai["support_url"],
                    "privacyPolicyURL": openai["privacy_policy_url"],
                    "termsOfServiceURL": openai["terms_of_service_url"],
                    "defaultPrompt": config["examples"]["en"],
                    "brandColor": openai["brand_color"],
                    "brandColorDark": openai["brand_color_dark"],
                    "composerIcon": "./assets/composer-icon.svg",
                    "logo": "./assets/logo.svg",
                },
                "review": {
                    "test_cases": {
                        "positive": [_case(c, ("description", "prompt", "tools_triggered", "expected_behavior",
                                               "file_attachment_urls")) for c in review["test_cases"]["positive"]],
                        "negative": [_case(c, ("description", "prompt")) for c in review["test_cases"]["negative"]],
                    },
                    "demo_recording_url": review["demo_recording_url"],
                    "commerce": review["commerce"],
                    "commerce_description": review["commerce_description"],
                },
                "publication": {"release_notes": openai["release_notes"]},
            }
        },
    }


def _case(case, keys):
    return {key: case[key] for key in keys if key in case}


def _servers(config, openai):
    mcp = config["mcp"]
    return {
        "$schema": f"{SCHEMA}/mcp.schema.json",
        "mcpServers": {
            mcp["server_key"]: {
                "type": mcp["transport"],
                "url": mcp["url"],
                "extensions": {"com.openai": {"auth": {"type": mcp["auth"], "client": {"mode": openai["oauth_client"]}}}},
            }
        },
    }


def _skill_yaml(config, openai, skill):
    mcp = config["mcp"]
    q = json.dumps  # a JSON string is a YAML double-quoted scalar
    return "\n".join([
        "interface:",
        f"  display_name: {q(skill['display_name'])}",
        f"  short_description: {q(skill['short_description'])}",
        f"  icon_small: {q('./' + SKILL_ICON)}",
        f"  default_prompt: {q(skill['default_prompt'])}",
        "dependencies:",
        "  tools:",
        f"    - type: {q('mcp')}",
        f"      value: {q(mcp['server_key'])}",
        f"      description: {q(openai['server_description'])}",
        f"      transport: {q(SKILL_TRANSPORTS[mcp['transport']])}",
        f"      url: {q(mcp['url'])}",
        "",
    ]).encode()


def _json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
