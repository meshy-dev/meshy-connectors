"""One module per platform. Each exports `export(config, sources) -> {path: bytes}`.

`config` is the merged, schema-checked connector; `sources` holds the files it
names, read from base/: `icon` as bytes, `skill` as text with its variables
expanded, `license` as bytes, `cli_skills` as {skill: {path: bytes}}
assembled by cli_skills.py, and `buddy_app` as {path: bytes}, every file of
host.buddy_app.source with the variables in its pages expanded. The last four
are there only when the config names them. An exporter only maps fields to the
platform's files and names; it never decides content.
"""

from . import buddy_app, kimi, minimax, openai, workbuddy

EXPORTERS = {"buddy_app": buddy_app.export, "kimi": kimi.export, "minimax": minimax.export, "openai": openai.export,
             "workbuddy": workbuddy.export}
