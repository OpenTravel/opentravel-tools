const modes = [
  ["opentravel", "OpenTravel"],
  ["custom", "Custom URL"],
  ["local", "Local folder"],
];

export default function SourcePicker({
  visible, mode, chooseMode, selectedChoice, releaseGroups, release, chooseRelease, retry, listReleases,
  address, setAddress, loadAddress, loadFiles, openOfflineSnapshot, feedback, skipped,
}) {
  return <section className="source-panel" id="source-panel" aria-labelledby="source-heading" hidden={!visible}>
    <h1 id="source-heading">Model source</h1>
    <fieldset className="source-options" aria-label="Choose a model source">
      {modes.map(([value, label], index) => <label key={value}>
        <input type="radio" name="source-mode" value={value} checked={value === mode}
          ref={value === mode || (!mode && index === 0) ? selectedChoice : undefined} onChange={() => chooseMode(value)} />{label}
      </label>)}
    </fieldset>
    <div id="opentravel-source" hidden={mode !== "opentravel"}>
      <label htmlFor="opentravel-release">Release folder</label>
      <select id="opentravel-release" value={release} disabled={!releaseGroups.length}
        onChange={(event) => chooseRelease(event.target.value)}>
        <option value="">Select a release</option>
        {!!releaseGroups.length && <optgroup label="Latest releases">
          {releaseGroups.map(({ version, releases: [{ name }] }) => <option key={name} value={name}>
            {`OTA ${version} · ${name} (latest)`}
          </option>)}
        </optgroup>}
        {releaseGroups.filter(({ releases }) => releases.length > 1).map(({ version, releases }) => (
          <optgroup key={version} label={`OTA ${version} archive`}>
            {releases.slice(1).map(({ name }) => <option key={name} value={name}>{name}</option>)}
          </optgroup>
        ))}
      </select>
      <button className="action" type="button" id="retry-releases" hidden={!retry} onClick={() => listReleases()}>
        Retry loading releases
      </button>
    </div>
    <form id="github-source" hidden={mode !== "custom"} onSubmit={(event) => {
      event.preventDefault();
      loadAddress();
    }}>
      <label htmlFor="github-url">Model URL</label>
      <p className="source-url-help" id="source-url-help">Use a public GitHub link to a repository, folder, or model file.</p>
      <div className="source-url-field">
        <input id="github-url" type="url" required placeholder="https://github.com/…" aria-describedby="source-url-help"
          value={address} onChange={(event) => setAddress(event.target.value)} />
        <button className="source-url-submit" type="submit" aria-label="Load GitHub source" title="Load GitHub source">
          <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="1.75"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m22 2-7 20-4-9-9-4 20-7Z M22 2 11 13" />
          </svg>
        </button>
      </div>
    </form>
    <div id="local-source" hidden={mode !== "local"}>
      <label htmlFor="local-folder">Open local folder</label>
      <input id="local-folder" type="file" webkitdirectory="" multiple onChange={(event) => {
        const files = [...event.currentTarget.files];
        event.currentTarget.value = "";
        if (files.length) loadFiles(files);
      }} />
      {openOfflineSnapshot && <button className="action" type="button" onClick={openOfflineSnapshot}>Open offline snapshot</button>}
    </div>
    <p id="source-status" role="status" data-error={feedback.error}>{feedback.text}</p>
    <details id="source-skipped" hidden={!skipped.length}>
      <summary>Skipped files</summary>
      <ul>{skipped.map((file, index) => <li key={index}>{file}</li>)}</ul>
    </details>
  </section>;
}
