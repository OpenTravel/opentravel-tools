import { useEffect, useState } from "react";
import { api } from "./api.js";
import { Dialog, Field } from "./components.jsx";

export function GitHubDialog({ kind, workspace, onResult, onClose }) {
  const [issues, setIssues] = useState(null);
  const [error, setError] = useState(null);
  const opening = kind === "github-open";
  useEffect(() => {
    if (!opening) return;
    const controller = new AbortController();
    api("github/issues", { signal: controller.signal })
      .then(setIssues)
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [opening]);

  async function submit(values) {
    const body = opening ? { issue: Number(values.get("issue")) } : {
      summary: values.get("summary").trim(),
      compatibility: values.get("compatibility").trim(),
      evidence: values.get("evidence").split("\n").map((path) => path.trim()).filter(Boolean),
    };
    const result = await api(opening ? "github/open" : "github/sync", { body });
    await onResult(result, opening);
  }

  return (
    <Dialog title={opening ? "Open assigned issue" : "Sync draft to GitHub"}
      onClose={onClose} onSubmit={submit} submitLabel={opening ? "Open issue" : "Sync draft"}>
      {opening ? (
        <>
          <p>Integration branch <strong>{workspace.branch}</strong></p>
          {error ? <p role="alert">{error}</p> : issues === null ? <p role="status">Loading assigned issues…</p> :
            issues.length ? (
              <Field label="Specifications issue">
                <select name="issue" defaultValue="" required>
                  <option value="" disabled>Choose an issue</option>
                  {issues.map((item) => <option value={item.number} key={item.number}>#{item.number} {item.title}</option>)}
                </select>
              </Field>
            ) : <p>No open issues assigned to you in this edition.</p>}
        </>
      ) : (
        <>
          <p>Specifications issue #{workspace.issue} · {workspace.branch}</p>
          <Field label="Release note summary"><textarea name="summary" rows={3} defaultValue={workspace.summary || ""} required /></Field>
          <Field label="Compatibility or migration impact"><textarea name="compatibility" rows={3} defaultValue={workspace.compatibility || ""} required /></Field>
          <Field label="Evidence file paths (optional)"><textarea name="evidence" rows={2} defaultValue={(workspace.evidence || []).join("\n")}
            placeholder="One repository-relative path per line" /></Field>
        </>
      )}
    </Dialog>
  );
}
