# OpenTravel Object Model plugin

Search and inspect OpenTravel 2.0 libraries, find published REST and SOAP contracts, and validate payloads. OpenTravel Object Model includes four portable [Agent Skills](https://agentskills.io/specification) and a read-only Python CLI. Use them with Claude Code, Codex, GitHub Copilot, Cursor, or another compatible coding agent that can run the CLI in its working environment.

## Install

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
cp "$plugin/requirements.txt" "$plugin/LICENSE.txt" "$plugin/NOTICE.txt" "$plugin/README.md" "$destination/"
sed 's|\.\./\.\./assets/|./assets/|g' \
  "$repo/skills/$skill/agents/openai.yaml" > "$destination/agents/openai.yaml"
```

Use your agent's skill picker or mention the skill by name in a prompt. In a hosted session, make the Python environment, model or release artifacts, and any payload files available to that session.

### Install all four skills as a Codex plugin

This package bundles the four canonical skills selected in [the bundle configuration](https://github.com/OpenTravel/opentravel-tools/blob/main/skills/bundles.json). Add the OpenTravel Tools checkout as a repo marketplace and install the package.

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

Use GitHub CLI (`gh`) for the optional public release download. The CLI can also read model and publication folders that you supply locally.

## Choose sources

| Input | Use |
| --- | --- |
| `--authored-root` or `OTM_AUTHORED_ROOT` | Search and inspect a supplied `.otm` directory such as the `OTM/` subtree of the OpenTravel repository snapshot. |
| `--publication-root` or `OTM_PUBLICATION_ROOT` | Browse, resolve, or validate against an extracted publication. Supply `--release` or `OTM_RELEASE` to identify the edition. |
| `--release 2020A` | Select the pinned public 2020A increment from the local cache after fetching it. |
| `--library` | Narrow to a library name, `name@version`, filename, or exact source-relative path. This selector is independent of the release. |

Discovery uses the authored source when configured and no release is selected. Use `--source published` for schema discovery. Setting an edition selects published evidence by default. Operations and wire validation always use the selected publication. JSON output reports the source kind, path, edition, and revision when known. A missing artifact or ambiguous match stays within that selection.

The complete authored model is supplied separately. The historical public OTA 2.0 packages are incremental. An incremental package can expose schemas and operations for its covered scope. Authored metadata such as facets and import provenance requires an authored snapshot.

## Public 2020A walkthrough

Use the complete extracted 2020A increment as `--publication-root`, or fetch the pinned public copy using GitHub CLI. Fetch writes only the artifact cache under `OTM_CACHE_DIR` or the user cache directory. Other commands read local inputs. The public cache identifies the pinned commit and checks the Git blob digests on download.

```sh
otm fetch --release 2020A
otm search FacilityID --release 2020A --library Organization@4.1.0
otm inspect FacilityID --release 2020A --library OpenTravel_2020A_ObjectSuite_Resources/json/Organization_4_1_0.schema.json
otm resolve 'POST /Facilities' --release 2020A
printf '%s\n' '{"@type":"FacilityID"}' > facility.json
otm validate 'POST /Facilities' --release 2020A --direction request \
  --media-type application/json --payload facility.json
```

If a schema appears in multiple contract directories, rerun `inspect` with the exact source-relative path returned in the candidates. Change the payload to `{}` to see the required `@type` property failure. The same commands accept `--publication-root /path/to/OTA2.0_2020A_ObjectSuite` for offline use. [Pinned 2020A publication](https://github.com/OpenTravel/opentravel-specifications/tree/f9c57e388244bb15b490427b04fff4143d9b1f45/object-model/OTA2.0/releases/OTA2.0_2020A_ObjectSuite)

## Authored inspection and 2026A

```sh
export OTM_AUTHORED_ROOT=/path/to/opentravelmodel.net/OTM
otm search 'room classification' --library Hospitality@2.0.0
otm inspect RoomCharacteristics_Summary --library Hospitality@2.0.0
otm inspect GuestRoomInfo_Enum --library CodeList@4.0.0

# Supply the extracted directory containing the REST resource and its companion files.
otm resolve FindSinglePropertyOffers --release 2026A \
  --publication-root /path/to/HospitalityOffers_HospitalityOffersResource/v2_0_0
printf '%s\n' '{"@type":"HospitalityOffersQueryFindHospitalityOffers"}' > offers.json
otm validate FindSinglePropertyOffers --release 2026A \
  --publication-root /path/to/HospitalityOffers_HospitalityOffersResource/v2_0_0 \
  --direction request --media-type application/json --payload offers.json

# Supply a well-formed extracted XML compiler output with the WSDL and its imports.
otm resolve CreateOrder --release 2026A --publication-root /path/to/services \
  --library Order_Trim_Order_5_0_0.wsdl --soap-binding OrderBinding
printf '%s\n' '<CreateOrderRQ xmlns="http://www.opentravel.org/OTM/order/v5" version="5" timeStamp="2026-01-01T00:00:00Z"/>' > order.xml
otm validate CreateOrder --release 2026A --publication-root /path/to/services \
  --library Order_Trim_Order_5_0_0.wsdl --direction request \
  --media-type text/xml --payload order.xml
```

For an export with malformed XSD annotations, use Modeler to prepare and check a separate publication candidate, then point the plugin at that candidate and record its provenance. The plugin reports invalid or missing schema artifacts as incomplete and keeps source files intact. Some compiler-provided samples contain payload errors or use a named wrapper. Test the actual operation's selected wire schema. [Modeler publication guide](https://github.com/OpenTravel/opentravel-tools/blob/main/apps/object-modeler/README.md#export-and-validate)

Use `--status` for a particular HTTP response. Supported checks include standalone JSON Schemas, Swagger 2 and OpenAPI operation schemas as described by the tool, XSD roots, and WSDL 1.1 document/literal SOAP envelopes or bare XML bodies. The result identifies which SOAP layers were checked. Business rules, transport, WS-Security, and SOAP faults are outside these checks. CLI exit status is `0` for success, `1` for invalid payloads, and `2` for incomplete, unsupported, or ambiguous inputs and other command errors.

## Skill routing

| Prompt | Skill |
| --- | --- |
| “Find OpenTravel objects for room classification.” | `otm-search-model` |
| “Inspect the fields and imported types on RoomCharacteristics_Summary.” | `otm-inspect-model` |
| “Which published contract handles POST /Facilities in 2020A?” | `otm-resolve-operation-contract` |
| “Check this JSON file against the 2020A Facilities request.” | `otm-validate-payload` |

## Artwork and standalone distributions

The plugin and standalone skills share the vector logo and the 256, 512, and 1024 px PNG alternatives under `assets/`. Use the PNG size requested by the destination registry.

Run the synthetic CI fixtures with `python3 -B -m unittest discover -s tests` from the plugin directory. The local snapshots and OpenTravel publications are supplied separately from the plugin package. See the [tooling license](LICENSE.txt) and [attribution notice](NOTICE.txt).
