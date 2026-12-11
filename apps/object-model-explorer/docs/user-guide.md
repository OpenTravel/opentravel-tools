# Object Model Explorer User Guide

Use the Explorer to read OpenTravel 2.0 libraries and published XML or JSON schemas in your browser. An authored OTM library describes model entities and their relationships. A published schema describes the structure of XML or JSON messages.

## Choose a model source

[Open the Object Model Explorer](https://opentravel.github.io/opentravel-tools/explorer/). Under **Model source**, choose one of these options.

| Option | What to open |
| --- | --- |
| **OpenTravel** | Choose a published OpenTravel 2.0 release from **Release folder**. |
| **Custom URL** | Paste a public GitHub link to a repository, folder, or model file in **Model URL**, then press Enter or select the paper-plane button (**Load GitHub source**). Use a full commit SHA in the URL when you need to reopen the same revision. |
| **Local folder** | Use **Open local folder** to select a folder containing `.otm`, `.xsd`, or `.schema.json` files. Extract ZIP archives first. The Explorer reads local files in your browser and keeps them on your device. |

Use **Change model source** in the toolbar to switch sources. Refreshing the page opens the source picker again.

## Browse a published schema

This walkthrough finds the `RoomStay` declaration in an OpenTravel JSON Schema.

1. Choose **OpenTravel**, then select `OTA2.0_2020A_ObjectSuite` from **Release folder**.
2. In the catalog, open **OpenTravel_2020A_ObjectSuite_Resources**, then **json**. Select **Hospitality** (version `2.0.0`).
3. In **Dictionary**, type `RoomStay` in **Filter declarations**, then expand **RoomStay** to see its definition. Short tables show all entries and omit the filter.
4. Open **Raw Content** to read the entire schema, or select **Download file** to save `Hospitality_2_0_0.schema.json`. Use **General Info** to check the filename or version.

For an XML Schema, open an `.xsd` file from a publication and use the same **Dictionary** and **Raw Content** tabs.

## Inspect an authored OTM library

Select **Local folder** and open the root of your authored snapshot so the Explorer can find related libraries. You can also load a public GitHub folder with **Custom URL**. To try the steps without a snapshot, save this small example as `Demo_1_0_0.otm` in an empty folder and open that folder.

```xml
<Library xmlns="urn:otm">
  <Namespace>urn:demo</Namespace>
  <Name>Demo</Name>
  <BusinessObject name="Guest"/>
  <BusinessObject name="Reservation">
    <Summary>
      <Element name="PrimaryGuest" type="Guest"/>
      <Element name="OtherGuest" type="missing:Guest"/>
    </Summary>
  </BusinessObject>
</Library>
```

1. Browse the catalog to your library and open its **Dictionary**. Select an entity from **Library entities**. Use **Filter entities** if the table offers it. In the example, open **Demo**, then **Reservation**.
2. In the entity's **Dictionary**, follow a linked type under **Details** to its definition. In the example, find **PrimaryGuest** in the **Summary** table and follow its **Guest** type.
3. Open **Where-Used** on the target entity to see what refers to it. In the example, **Direct where-used** lists **Reservation**. At the library level, **Uses / Where-Used** shows relationships between loaded libraries.
4. Open **Errors & Warnings** on the entity or library you want to check. In the example, return to **Reservation** to see a warning about the undeclared prefix in `missing:Guest`.

When the source includes captured validation records, the Explorer can show those findings. Otherwise, it reports any findings from its limited **Local checks**, such as duplicate entity names or undeclared reference prefixes. A clean local check does not establish that the model is valid for publication. **Releases**, **Assemblies**, and **History** depend on published records in the selected source.

## When a source won't open

- **GitHub rate limit.** Try again later, or download and extract the source and use **Local folder**. If the release list failed to load, select **Retry loading releases** when you're ready to try again.
- **Old OpenTravel release link.** Use the current [OpenTravel release folders](https://github.com/OpenTravel/opentravel-specifications/tree/main/object-model/OTA2.0/releases), or select the original folder from the [revision before the release folders moved](https://github.com/OpenTravel/opentravel-specifications/tree/28dcc880acf2d22a8a5e93d20174971080b6846c/OTA2.0).
- **Missing files.** Check the folder for supported file extensions. If only some files loaded, open **Change model source** and look under **Skipped files** before selecting another source.
- **Missing reference targets.** Open a folder that includes both the library and its dependencies. Locally calculated references only cover the files in the selected source.
