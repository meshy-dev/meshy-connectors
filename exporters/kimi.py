"""Kimi Plugin package: kimi.plugin.json, the locale files and the skill.

Field names, paths and limits are those of Kimi's plugin manifest schema
(statics.kimi.ai/catalog/schemas/kimi.plugin.schema.json) and the packages in
Kimi's own catalog (Cloudflare and Supabase 0.1.14), 2026-12. The interface is
written in one language and locales/ holds a complete translation into the
other; the Chinese file is there even when Chinese is the default, since Kimi's
Chinese interface showed other texts without it. Kimi takes the icon as a
public URL only, so the package carries no image. mcpServers' auth is not in
the schema; Kimi's own packages set it to oauth for a server Kimi signs users
in to.
"""

import json
import re
import unicodedata

SCHEMA = "https://statics.kimi.ai/catalog/schemas/kimi.plugin.schema.json"
LOCALES = {"zh": "zh-CN", "en": "en-US"}
# The manifest's name.
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_SHORT_DESCRIPTION = 20
MAX_LONG_DESCRIPTION = 500
MAX_PROMPT = 60
# Kimi spells the transport its own way.
TRANSPORTS = {"streamable-http": "http"}


def export(config, sources):
    kimi = config["host"].get("kimi")
    if kimi is None:
        raise ValueError("the kimi exporter needs host.kimi (layers/host/kimi.yaml)")
    if "skill" not in sources:
        raise ValueError("the kimi exporter ships the hosted-MCP skill: it needs skill")
    if not NAME.match(config["id"]):
        raise ValueError(f"id {config['id']!r} is not a Kimi plugin name")
    for language in LOCALES:
        _check(config, kimi, language)

    default = kimi["language"]
    other = next(language for language in LOCALES if language != default)
    mcp = config["mcp"]
    manifest = {
        "$schema": SCHEMA,
        "name": config["id"],
        "version": config["version"],
        "description": config["description"]["en"],
        "keywords": kimi["keywords"],
        "author": config["author"],
        "homepage": kimi["website_url"],
        "skills": "./skills/",
        "interface": {
            "defaultLocale": LOCALES[default],
            "locales": "./locales/",
            **_texts(config, kimi, default),
            "websiteURL": kimi["website_url"],
            "iconUrl": kimi["icon_url"],
            "hostKind": "hosted",
            "brandColor": kimi["brand_color"],
        },
        "mcpServers": {
            mcp["server_key"]: {
                "url": mcp["url"],
                "transport": TRANSPORTS[mcp["transport"]],
                "auth": mcp["auth"],
                "toolTimeoutMs": mcp["timeout_ms"],
            }
        },
    }
    manifest["interface"]["mcpOverrides"][mcp["server_key"]]["iconUrl"] = kimi["icon_url"]
    return {
        "kimi.plugin.json": _json(manifest),
        **{f"locales/{LOCALES[language]}.json": _json(_texts(config, kimi, language))
           for language in sorted({other, "zh"})},
        f"skills/{config['skill']['name']}/SKILL.md": sources["skill"].encode(),
    }


def _texts(config, kimi, language):
    # Every text the interface shows, in one language: the manifest's in its
    # default language, each locale file's in its own.
    return {
        "displayName": config["display_name"][language],
        "shortDescription": kimi["short_description"][language],
        "longDescription": config["description"][language],
        "developerName": config["author"],
        "tryPrompts": config["examples"][language],
        "mcpOverrides": {
            config["mcp"]["server_key"]: {
                "displayName": config["display_name"][language],
                "description": kimi["server_description"][language],
            }
        },
        "skillOverrides": {
            config["skill"]["name"]: {
                "displayName": kimi["skill_display_name"][language],
                "description": kimi["skill_description"][language],
            }
        },
    }


def _check(config, kimi, language):
    short = kimi["short_description"][language]
    if len(short) > MAX_SHORT_DESCRIPTION or _ends_in_punctuation(short):
        raise ValueError(f"host.kimi.short_description.{language}: at most {MAX_SHORT_DESCRIPTION} characters, "
                         "no trailing punctuation")
    if len(config["description"][language]) > MAX_LONG_DESCRIPTION:
        raise ValueError(f"description.{language} is over {MAX_LONG_DESCRIPTION} characters")
    for prompt in config["examples"][language]:
        if len(prompt) > MAX_PROMPT or _ends_in_punctuation(prompt) or prompt.startswith("/"):
            raise ValueError(f"examples.{language}: {prompt!r} is not a Kimi try prompt (at most {MAX_PROMPT} "
                             "characters, no trailing punctuation, no slash command)")


def _ends_in_punctuation(text):
    # Neither the card tagline nor a try prompt may end in punctuation, in
    # either language: any Unicode punctuation, brackets and quotes included.
    return unicodedata.category(text[-1]).startswith("P")


def _json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
