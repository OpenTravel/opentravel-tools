# OpenTravel Object Model plugin

Search and inspect OpenTravel 2.0 libraries, find published REST and SOAP contracts, validate payloads, and assess release candidates. OpenTravel Object Model includes five portable [Agent Skills](https://agentskills.io/specification) and a read-only Python CLI. Use them with Claude Code, Codex, GitHub Copilot, Cursor, or another compatible coding agent that can run the CLI in its working environment.

## Install

### Ask your coding agent to install

Open the project where you want to use the skills, then paste this prompt into your agent. Replace the bracketed choices.

```text
Follow the installation guide at https://github.com/OpenTravel/opentravel-tools/tree/main/plugins/opentravel-object-model#install.

I'm using [Claude Code, Codex, GitHub Copilot, Cursor, or another compatible agent].
Install [the full Codex plugin, or the individual skills I name]. For individual
skills, use this project's skills directory and include the shared CLI and
supporting files. Check whether the requested skills are discoverable and tell me
if I need to start a new session.
```

### Install individual skills

Choose a project skills directory for your agent and a definition from the [canonical skills directory](https://github.com/OpenTravel/opentravel-tools/tree/main/skills).

| Coding agent | Project skills directory | Guide |
| --- | --- | --- |
| Claude Code | `.claude/skills/` | [Claude Code skills](https://code.claude.com/docs/en/skills) |
| Codex | `.agents/skills/` | [Codex skills](https://developers.openai.com/codex/skills) |
| GitHub Copilot | `.github/skills/` | [Copilot agent skills](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/add-skills) |
| Cursor | `.cursor/skills/` | [Cursor skills](https://cursor.com/docs/context/skills) |

Run this from your project directory. Set `skills_dir` to the directory for your agent. Repeat for each skill you want. The copied directory includes its own CLI, dependencies list, artwork, and notices.

```sh
repo=/absolute/path/to/opentravel-tools
plugin="$repo/plugins/opentravel-object-model"
skills_dir=.claude/skills
skill=otm-search-model
destination="$skills_dir/$skill"

mkdir -p "$destination"
cp -R "$repo/skills/$skill/." "$destination/"
cp -R "$plugin/scripts" "$plugin/assets" "$destination/"
cp "$plugin/requirements.txt" "$plugin/README.md" "$destination/"
sed 's|\.\./\.\./assets/|./assets/|g' \
  "$repo/skills/$skill/agents/openai.yaml" > "$destination/agents/openai.yaml"
```

Use your agent's skill picker or mention the skill by name in a prompt. In a hosted session, make the Python environment, model or release artifacts, and any payload files available to that session.

### Install all five skills as a Codex plugin

This package bundles the five canonical skills selected in [the bundle configuration](https://github.com/OpenTravel/opentravel-tools/blob/main/skills/bundles.json). Add the OpenTravel Tools checkout as a repo marketplace and install the package.

```sh
codex plugin marketplace add /absolute/path/to/opentravel-tools
codex plugin add opentravel-object-model@opentravel-tools
```

In Codex desktop, you can also select **OpenTravel Tools** in the Plugins Directory. Start a new chat after installing.

## Run the CLI

The CLI needs Python 3.11 or later. Set `tool_root` to the plugin directory or to the directory of an installed individual skill. Install the dependencies in the Python environment your agent will use.

```sh
tool_root=/absolute/path/to/opentravel-tools/plugins/opentravel-object-model
python3 -m pip install -r "$tool_root/requirements.txt"
otm() { python3 -B "$tool_root/scripts/otm.py" "$@"; }
```

Supply local model or publication folders. If you want to download a supported public release, install GitHub CLI (`gh`) and run `otm fetch --help` to see the available choices.

## Choose sources

| Input | Use |
| --- | --- |
| `--authored-root` or `OTM_AUTHORED_ROOT` | Search and inspect a supplied `.otm` directory such as the `OTM/` subtree of the OpenTravel repository snapshot. |
| `--publication-root` or `OTM_PUBLICATION_ROOT` | Browse, resolve, or validate against an extracted publication. |
| `--release` or `OTM_RELEASE` | Identify the selected publication edition or select a release already downloaded to the local cache. |
| `--library` | Narrow to a library name, `name@version`, filename, or exact source-relative path. This selector is independent of the release. |

Discovery uses the authored source when configured and no release is selected. Use `--source published` for schema discovery. Setting an edition selects published evidence by default. Operations and wire validation always use the selected publication. JSON output reports the source kind, path, edition, and revision when known. A missing artifact or ambiguous match stays within that selection.

The complete authored model is supplied separately. The historical public OTA 2.0 packages are incremental. An incremental package can expose schemas and operations for its covered scope. Authored metadata such as facets and import provenance requires an authored snapshot.

## Payload validation

Use `--status` for a particular HTTP response. Supported checks include standalone JSON Schemas, Swagger 2 and OpenAPI operation schemas as described by the tool, XSD roots, and WSDL 1.1 document/literal SOAP envelopes or bare XML bodies. The result identifies which SOAP layers were checked. Business rules, transport, WS-Security, and SOAP faults are outside these checks. CLI exit status is `0` for success, `1` for invalid payloads, and `2` for incomplete, unsupported, or ambiguous inputs and other command errors.

## Assess a release candidate

Use the assessment, acceptance scenarios, semantic diff and generated artifacts from the [Modeler release assessment](../../apps/object-modeler/docs/release-assessment.md). The skill reports evidence for human release review.

## Skill routing

| Prompt | Skill |
| --- | --- |
| “Find OpenTravel objects for room classification.” | `otm-search-model` |
| “Inspect the fields and imported types on RoomCharacteristics_Summary.” | `otm-inspect-model` |
| “Which published contract handles this REST operation?” | `otm-resolve-operation-contract` |
| “Validate this JSON request against the selected operation.” | `otm-validate-payload` |
| “Does this pinned candidate address its model-change issues?” | `otm-assess-release` |

## Artwork and standalone distributions

The plugin and standalone skills share the vector logo and the 256, 512, and 1024 px PNG alternatives under `assets/`. Use the PNG size requested by the destination registry.

The local snapshots and OpenTravel publications are supplied separately from the plugin package. See the [tooling license](LICENSE.txt) and [attribution notice](NOTICE.txt).
