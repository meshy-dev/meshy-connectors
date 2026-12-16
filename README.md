# meshy-connectors

Builds the packages that connect a host to Meshy's hosted MCP server (`mcp.meshy.ai`, `mcp.meshy.cn`) from one source: WorkBuddy, MiniMax, OpenAI's plugin directory (ChatGPT and Codex) and Claude's directory today, then Kimi. Each package is the server's connection settings (on MiniMax, the App that holds them), its skills, and the name, description, examples and icon a host shows. The skills are one hosted-MCP skill, or on OpenAI and Claude Meshy's two CLI skills with the hosted tools' routing laid over them. Claude's connector listing takes no file, so its package is the sheet of values to enter in Claude's developer portal.

Not built here: the CLI and its skills (meshy-3d-agent; this repo vendors the two skills from one of its tags), the local MCP server, and the Antigravity plugin, which keeps its own repo. The skills-only Codex package is retired: `openai-ai` carries both skills to ChatGPT and Codex.

## How a package is built

```
base/                    what a Meshy connector is: names, examples, MCP settings, the skill, the icon
  + layers/site/<site>   the server address (ai, cn)
  + layers/host/<host>   what the host can do and the fields only it reads (workbuddy, minimax, openai, claude)
  + layers/env/<env>     a test package's server (staging)
  + targets/<target>     identity, version, and the few fields only this package has
  → exporters/<platform> the platform's files, zipped into dist/<target>-<version>.zip
```

A target lists its layers, which apply in site, host, env order, one of each at most; the target file applies last.

- Objects merge key by key, arrays replace, and `null` deletes a key. Setting a key to the value it already has is an error.
- `{{ a.b }}` variables expand after the merge, in the config and in the skill text. The skill's name is `{{ mcp.server_key }}-skill`, so `meshy` ships `meshy-skill` and `meshy-3d` ships `meshy-3d-skill` from one file.
- Every layer is checked against `schema/connector.schema.json` for keys and types; the merged target is checked in full.
- Every change a layer makes to a value set before it is printed and kept in the build report.
- `cli_skills` ships skills vendored from another repo instead of the hosted-MCP skill: `vendor/meshy-3d-agent/` is one tag of meshy-3d-agent copied as it is (`scripts/sync_vendor.py`), and `base/openai/skills/` is laid over it. They take no variables; see [A new meshy-3d-agent release](#a-new-meshy-3d-agent-release).
- Exporters only map fields to a platform's files and names; they decide no content.

## Targets

| Target | Layers | Server | Version | Published |
|---|---|---|---|---|
| `workbuddy-ai` | site/ai, host/workbuddy | `mcp.meshy.ai` | 0.1.3 | yes |
| `workbuddy-cn` | site/cn, host/workbuddy | `mcp.meshy.cn` | 0.1.3 | yes |
| `workbuddy-ai-staging` | site/ai, host/workbuddy, env/staging | `mcp.staging.meshy.ai` | 0.1.2 | no, test only |
| `minimax-ai` | site/ai, host/minimax | `mcp.meshy.ai` | 0.1.2 | no, waiting for MiniMax |
| `openai-ai` | site/ai, host/openai | `mcp.meshy.ai` | 1.2.0 | yes |
| `claude-connector-ai` | site/ai, host/claude | `mcp.meshy.ai` | 1.0.0 | no, not submitted yet |
| `claude-plugin-ai` | site/ai, host/claude | `mcp.meshy.ai` | 1.2.0 | no, waiting for a meshy-3d-agent release |

At 0.1.1, `workbuddy-ai` and `workbuddy-cn` rendered file for file the hand-made 0.1.1 packages they replaced; since 0.1.2 every package takes `workbuddy-cn`'s description from base, under its own name; since 0.1.3 (0.1.2 for the unpublished two) the skill also names the hosted MCP's tools added since 0.1.1, and names the server's own tool definitions and instructions as what the tools follow. There is no China staging package: meshy.cn has no staging server, and its network cannot reach `*.meshy.ai`.

`openai-ai` is Meshy 3D in OpenAI's plugin directory, for ChatGPT and Codex: the hosted MCP server and the skills `meshy-3d-generation` and `meshy-3d-printing`. Their text is meshy-3d-agent's, except each `SKILL.md` and the added `references/tools.md`, which send work to the hosted tools first and to the Meshy CLI for what the tools do not do (UV unwrapping, model files from outside Meshy, print preparation). The package installs the CLI by exact version (`cli_skills.patches`), since the directory's skill check reports an install by version range as code from a mutable source. Its 1.2.0 is the hand-built 1.2.0 package it replaces, file for file, except for review fixes to both `SKILL.md` files and `references/tools.md`. Upload the zip as a new version of the existing plugin; publishing the approved version replaces the live one. Reviewer credentials go into the portal, never into the package.

`minimax-ai` is the US region's MiniMax Plugin. It holds no server address: MiniMax allows no OAuth in a plugin's `*.mcp.json`, so MiniMax's Connector connects to `mcp.meshy.ai` and signs users in, and the package's `meshy.app.json` names that App by its provider. MiniMax confirms the provider only after it has connected and tested the server (MiniMax's App (MCP Server) Integration Guide); until then `host.minimax.provider` holds the one Meshy proposes, and the package is not submitted. Submit the zip on MiniMax's form with the US region and the `name` from `plugin.json` (MiniMax's Plugin Development and Submission Guide, §9).

## Claude's directory

Claude's directory lists a product with its own remote MCP server twice ([Publish to the directory](https://claude.com/docs/directory/publish)): the server as an **MCP connector**, and a **plugin bundle** whose skills teach Claude to use it. The plugin's `.mcp.json` names the same URL, so someone with both sees one set of tools, and two listings submitted from one Claude organization can be paired. One target each, both from `layers/host/claude.yaml`:

| Target | What it builds | Where it goes |
|---|---|---|
| `claude-connector-ai` | `submission.md`, every value the portal asks for in the order of its steps, and `icon.png` | Typed into the developer portal, <https://claude.ai/directory/manage>: Submit new, then MCP connector. Nothing is uploaded but the icon |
| `claude-plugin-ai` | `.claude-plugin/plugin.json`, `.mcp.json`, `assets/icon.png` and `skills/` | The root of meshy-3d-agent, the public repository the directory reads the Meshy plugin from |

```bash
.venv/bin/python build.py claude-connector-ai claude-plugin-ai
unzip -p dist/claude-connector-ai-1.0.0.zip submission.md   # the sheet to fill the portal from
```

### The connector

- **Who submits.** Someone in the Claude organization that holds the Meshy plugin listing: only listings from one organization can be paired. On a Team plan that is an Owner; on an Enterprise plan an Owner, or a member an Owner gave the Directory permission through a custom role. The listing belongs to the organization it is submitted from, and its URL slug cannot change once it is published.
- **Before submitting.** The portal reads the tools from the server and flags any without a `title` or without a read-only or destructive hint; `submission.md` lists the tools it should show. The last step before the acknowledgments asks the submitter to confirm they ran every tool themselves, as a custom connector in Claude or with MCP Inspector. Generating spends credits, so run them on an account meant for that.
- **Credentials never go into the portal or into this repository.** A Community listing needs no test account. If Anthropic takes the listing into Verified review, a reviewer emails the primary contact for test access: answer with an account that has credits and a few finished models.
- **After submitting.** Anthropic scans the submission and by default lists it as a Community connector; some submissions also get a review from a person, with no fixed time. Questions and appeals go to the address the portal gives for connectors. Once it is listed, set `published: true` in the target and pair it with the plugin listing; the guide does not say where in the portal, so ask through the portal's help if it shows no control for it.
- **Later changes.** New or changed tools reach Claude when the server deploys them, with no resubmission; the tool names and texts the listing shows are edited in the portal and approved by a reviewer. Change them here first, build, and enter the new values from the sheet.

### The plugin

`claude-plugin-ai` builds what the Meshy plugin needs to use the hosted tools in Claude chat, where a skill has no terminal to run the Meshy CLI in: a `.mcp.json` for the server, and the two CLI skills with the routing the OpenAI package ships. Generation uses the hosted tools first and the CLI for what they do not do. A print job runs on the CLI from its first step where there is a terminal; without one, the tools make and size the model and hand over its STL or 3MF download. The skills are the OpenAI package's, file for file, without OpenAI's `agents/openai.yaml` and icons; a test holds the two together.

The directory follows meshy-3d-agent, so nothing here changes the listing until a release of that repository carries these files:

1. Build `claude-plugin-ai` from `main` and unzip it over a release branch of meshy-3d-agent. It replaces `.claude-plugin/plugin.json` and both `SKILL.md` files, patches `references/setup.md` to the exact CLI version, and adds `.mcp.json`, `assets/icon.png` and each skill's `references/tools.md`. Everything else in that repository stays as it is.
2. Bring that repository's own checks along in the same release. They are written for skills that drive the CLI alone, and with the package laid over the 1.1.0 release they fail on:
   - the release version, which its validator holds, and which its other plugin manifest and the "Current release" line of its README carry too;
   - each `SKILL.md`: the `metadata.requires` block, the opening that reads the meshy-cli skill, and the description that leaves the CLI to meshy-cli, none of which the routed text has;
   - the first-use paragraph of each `SKILL.md` and section 1 of `references/setup.md`, which the validator holds word for word and the package writes with an exact CLI version;
   - the words its contract tests look for in the generation skill's description.

   For each, either the check or the skill text changes; that is the release's decision, not this package's. Then run all of that repository's checks, and `claude plugin validate .` at the root, which runs a subset of the directory's checks. The README needs a link to the privacy policy, or keep `privacyPolicyUrl` in `plugin.json` as built.
3. Release it as the version `targets/claude-plugin-ai.yaml` names. The directory picks the release up from the branch or tag it follows, scans it, and publishes it as the listing's publish setting says.
4. Leave `vendor/` here on the tag before that release. A tag that already holds the routing cannot be vendored as the build stands: the overlay's `references/tools.md` would replace a vendored file and the patches would find nothing to change, so the build refuses it, for `openai-ai` as well. Taking such a tag means dropping the overlay and the patches for both hosts in one change, with a build that accepts a skill without an overlay; make that change when the tag exists, not before.

Claude Code users of the plugin have the CLI today. The release adds the hosted server beside it, with a sign-in of its own, and the routing above decides which of the two each job uses: try the release branch in Claude Code before tagging it.

## Usage

Python 3.11 or later.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build.py                    # every target into dist/
.venv/bin/python build.py workbuddy-cn       # one target
.venv/bin/python build.py --check            # rendered files against snapshots/, writes nothing
.venv/bin/python build.py --write-snapshots  # after a change, then commit snapshots/
.venv/bin/python -m unittest discover -s tests
.venv/bin/python scripts/sync_vendor.py --check  # vendor/ against its pinned tag, over the network
```

`dist/` (not committed) holds the zips, `SHA256SUMS` and `build-report.json`: the source commit, and per target its layers, version, zip digest, every file's digest and the overrides. The same tree zips to the same bytes.

## Changing a package

1. Edit `base/` to change every package, a layer to change the packages that use it, or a target to change one.
2. Bump `version` in every target whose files change.
3. Run `build.py --write-snapshots` and commit `snapshots/` with the change, so the PR shows exactly what each package will contain.
4. After the merge, build from `main`. The holder of the platform account uploads the zip from `dist/`; paste the build report into the ticket.

Once a target is `published: true`, its `id`, `mcp.server_key` and skill names stay as they are: hosts file installs and sign-ins under them.

### A new meshy-3d-agent release

1. `scripts/sync_vendor.py --tag vX.Y.Z` rewrites `vendor/meshy-3d-agent/` and pins the tag. Never edit `vendor/` by hand: the build checks every file against `vendor/meshy-3d-agent.json`.
2. When the tag changed a vendored `SKILL.md`, the build stops and prints its new sha256. Diff it against the previous tag, carry the change into `base/openai/skills/<skill>/SKILL.md`, then set `cli_skills.based_on` in `layers/host/openai.yaml`.
3. For a new CLI version, change `cli_skills.patches` and the versions the overlay's `SKILL.md` files name, together.
4. When the hosted tools change, take `base/hosted-tools/mcp.meshy.ai.json` again from the server's `tools/list`: the build checks every tool, parameter and result word the overlay names against it.
5. Bump `version` and write `release_notes` in `targets/openai-ai.yaml`, then write the snapshots and open the PR as above.

## Not here yet

- CI: snapshots, `vendor/` against its tag, the skill's tool names against each site's hosted `tools/list`, frozen identities, version bumps, no internal hosts in public packages.
- One hosted-MCP skill merged from today's WorkBuddy, GPT and Kimi texts. `base/skill/SKILL.md` is WorkBuddy's 0.1.1 skill plus the tools added since; the OpenAI package's is `base/openai/skills/_shared/references/tools.md`.
- The Kimi exporter.
- The Claude plugin's files in meshy-3d-agent: `claude-plugin-ai` builds them, and a release of that repository has to take them.
- `minimax-cn`, the China region's MiniMax package.
- The submodule in meshy-integrations.
