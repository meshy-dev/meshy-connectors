"""One module per platform. Each exports `export(config, sources) -> {path: bytes}`.

`config` is the merged, schema-checked connector; `sources` holds the files it
names, read from base/: `icon` as bytes, `skill` as text with its variables
expanded, `license` as bytes, and `cli_skills` as {skill: {path: bytes}}
assembled by cli_skills.py. The last three are there only when the config names
them. An exporter only maps fields to the platform's files and names; it never
decides content.
"""

from . import kimi, minimax, openai, workbuddy

EXPORTERS = {"kimi": kimi.export, "minimax": minimax.export, "openai": openai.export, "workbuddy": workbuddy.export}
