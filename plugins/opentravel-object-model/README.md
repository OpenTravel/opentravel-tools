# OpenTravel Object Model plugin

Search and inspect OpenTravel 2.0 libraries, find published REST and SOAP contracts, and validate payloads. The plugin includes a read-only local CLI and four Codex skills.

## Install

From a checkout of OpenTravel Tools, add the repo marketplace, then install the plugin.

```sh
codex plugin marketplace add /absolute/path/to/opentravel-tools
codex plugin add opentravel-object-model@opentravel-tools
```

In Codex desktop, you can also select **OpenTravel Tools** in the Plugins Directory. Start a new chat after installing. The CLI needs Python 3.11 or later. Use the Python environment that installed the dependencies when running it.

```sh
plugin=/absolute/path/to/opentravel-tools/plugins/opentravel-object-model
python3 -m pip install -r "$plugin/requirements.txt"
otm() { python3 -B "$plugin/scripts/otm.py" "$@"; }
```

The Marketplace package includes the shared CLI. It can run from any working directory. In a separately exported skill, use the copies of `scripts/` and `requirements.txt` beside its `SKILL.md`.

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

For an export with malformed XSD annotations, use Modeler to prepare and check a separate publication candidate, then point the plugin at that candidate and record its provenance. The plugin reports invalid or missing schema artifacts as incomplete and keeps source files intact. Some compiler-provided samples contain payload errors or use a named wrapper. Test the actual operation's selected wire schema. [Modeler publication guide](../../apps/object-modeler/README.md#export-and-validate)

Use `--status` for a particular HTTP response. Supported checks include standalone JSON Schemas, Swagger 2 and OpenAPI operation schemas as described by the tool, XSD roots, and WSDL 1.1 document/literal SOAP envelopes or bare XML bodies. The result identifies which SOAP layers were checked. Business rules, transport, WS-Security, and SOAP faults are outside these checks. CLI exit status is `0` for success, `1` for invalid payloads, and `2` for incomplete, unsupported, or ambiguous inputs and other command errors.

## Skill routing

| Prompt | Skill |
| --- | --- |
| “Find OpenTravel objects for room classification.” | `otm-search-model` |
| “Inspect the fields and imported types on RoomCharacteristics_Summary.” | `otm-inspect-model` |
| “Which published contract handles POST /Facilities in 2020A?” | `otm-resolve-operation-contract` |
| “Check this JSON file against the 2020A Facilities request.” | `otm-validate-payload` |

## Artwork and standalone distributions

The plugin uses `assets/ota-logo-white_bg.svg` as its vector logo and carries 256, 512, and 1024 px PNG alternatives. Choose the PNG size requested by the destination registry. When exporting an individual skill, copy its folder and include the shared `scripts/`, `requirements.txt`, `LICENSE.txt`, this README, and the artwork in the exported skill's `assets/`. Set that skill's `agents/openai.yaml` icon paths to `./assets/`. The installed plugin and separately exported skills use the same source artwork.

Run the synthetic CI fixtures with `python3 -B -m unittest discover -s tests` from the plugin directory. The local snapshots and OpenTravel publications are supplied separately from the plugin package. See [the tooling license](LICENSE.txt).
