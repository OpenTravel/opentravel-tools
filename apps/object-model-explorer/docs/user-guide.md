# Object Model Explorer User Guide

Use the Explorer to read OpenTravel 2.0 libraries and published OpenTravel 1.0 and 2.0 schemas in your browser. An authored OTM library describes model entities and their relationships. A published schema describes the structure of XML or JSON messages.

## Choose a model source

[Open the Object Model Explorer](https://opentravel.github.io/opentravel-tools/explorer/). Under **Model source**, choose one of these options.

| Option | What to open |
| --- | --- |
| **OpenTravel** | Choose a published OTA 2.0 or OTA 1.0 release from **Release folder**. The latest release from each series appears first. |
| **Custom URL** | Paste a public GitHub link to a repository, folder, or model file in **Model URL**, then press Enter or select the paper-plane button (**Load GitHub source**). Use a full commit SHA in the URL when you need to reopen the same revision. |
| **Local folder** | In a browser with folder-picker support, use **Open local folder** to select a folder containing `.otm`, `.xsd`, or `.schema.json` files. Extract ZIP archives first. The Explorer reads local files in your browser and keeps them on your device. |

Use **Change model source** in the toolbar to switch sources. Refreshing the page opens the source picker again.

## Browse a published schema

This walkthrough finds the `RoomStay` declaration in an OpenTravel JSON Schema.

1. Choose **OpenTravel**, then select `OTA2.0_2020A_ObjectSuite` from **Release folder**.
2. In the catalog, open **OpenTravel_2020A_ObjectSuite_Resources**, then **json**. Select **Hospitality** (version `2.0.0`).
3. In **Dictionary**, type `RoomStay` in **Filter declarations**, then expand **RoomStay** to see its definition. Short tables show all entries and omit the filter.
4. Open **Raw Content** to read the entire schema, or select **Download file** to save `Hospitality_2_0_0.schema.json`. Use **General Info** to check the filename or version.

For an XML Schema, open an `.xsd` file from a publication and use the same **Dictionary** and **Raw Content** tabs.

If GitHub rate-limits the release picker, open [the Hospitality schema on GitHub](https://github.com/OpenTravel/opentravel-specifications/blob/main/object-model/OTA2.0/releases/OTA2.0_2020A_ObjectSuite/OpenTravel_2020A_ObjectSuite_Resources/json/Hospitality_2_0_0.schema.json) and use **Download raw file**. Save it in an empty folder, open that folder with **Local folder**, and select **Hospitality** directly. Continue at step 3.

## Inspect an authored OTM library

If a model is already open, select the two-arrow **Change model source** button in the top-right toolbar. Then choose **Local folder** and open the root of your authored snapshot so the Explorer can find related libraries. You can also load a public GitHub folder with **Custom URL**.

To try the steps without a snapshot, save this example in an empty folder as a plain-text file named `Demo_1_0_0.otm`. Check that your editor kept the `.otm` extension, then open the folder.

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

For files opened through the regular source picker, **Errors & Warnings** says the selected source has no published validation record and lists any **Local checks** findings, such as duplicate entity names or undeclared reference prefixes. Local checks cover a few common issues. Publication requires its own validation. An [offline snapshot built with captured view data](../README.md#build-an-offline-model-copy) can also show captured validation and records for **Releases**, **Assemblies**, and **History** when available.

## When a source won't open

- **GitHub rate limit.** Try again later, or download and extract the source and use **Local folder**. If the release list failed to load, select **Retry loading releases** when you're ready to try again.
- **Old OpenTravel release link.** Use the current [OpenTravel release folders](https://github.com/OpenTravel/opentravel-specifications/tree/main/object-model/OTA2.0/releases), or select the original folder from the [revision before the release folders moved](https://github.com/OpenTravel/opentravel-specifications/tree/28dcc880acf2d22a8a5e93d20174971080b6846c/OTA2.0).
- **Missing files.** Check the folder for supported file extensions. If only some files loaded, open **Change model source** and look under **Skipped files** before selecting another source.
- **Missing reference targets.** Open a folder that includes both the library and its dependencies. Locally calculated references only cover the files in the selected source.
