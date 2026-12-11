# OpenTravel Agent Skills

The folders here are the canonical, editable definitions of the individual skills. Use the [standalone installation instructions](../plugins/opentravel-object-model/README.md#install-individual-skills) to package a skill with the OpenTravel CLI, dependencies, artwork, license, and notice for your coding agent.

Each OTM skill includes the tooling license and attribution notice. The sync script copies both from the [OpenTravel Object Model plugin](../plugins/opentravel-object-model/) into the canonical skill directories and their generated plugin copies.

## Assemble a plugin

Each key in `bundles.json` identifies a directory under `plugins/`. Its list selects the skills to include for that plugin's audience. For a new bundle, supply its own plugin manifest and the runtime and assets its skills need, then add its list here.

After changing a definition or selection, run the following from the repository root and include the generated changes in the same PR.

```sh
python3 scripts/sync_plugin_skills.py
python3 scripts/sync_plugin_skills.py --check
```

Plugin `skills/` directories are generated copies. The checked-in bundles allow marketplace installation directly from a checkout.
