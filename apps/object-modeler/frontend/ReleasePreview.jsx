import { useEffect, useState } from "react";
import { api } from "./api.js";
import { Table } from "./components.jsx";
import { DiffCards } from "./Review.jsx";

const issueStates = {
  planned: "Planned",
  "under review": "Under review",
  integrated: "Integrated",
  deferred: "Deferred",
  published: "Published",
};

function ExternalLink({ url, children }) {
  return url
    ? <a href={url} target="_blank" rel="noopener noreferrer">{children}</a>
    : <>{children}</>;
}

function CandidateChecks({ checks, assessment }) {
  return (
    <section className="review-group">
      <h2>Checks and generated contracts</h2>
      {checks.state === "unavailable" && <p className="quiet">No GitHub checks are available for this candidate.</p>}
      {checks.items.length > 0 && (
        <Table headings={["Check", "Result"]}>
          {checks.items.map((check, index) => (
            <tr key={index}>
              <td><ExternalLink url={check.url}>{check.name}</ExternalLink></td>
              <td>{check.stale ? "Stale" : (check.conclusion || check.state).replaceAll("_", " ")}</td>
            </tr>
          ))}
        </Table>
      )}
      {assessment.message && <p className="quiet">{assessment.message}</p>}
      {assessment.state === "stale" && assessment.sha && <p>Assessment commit <code>{assessment.sha}</code></p>}
      {assessment.state === "available" && (
        <>
          {assessment.gate && <p>Assessment result <strong>{assessment.gate}</strong></p>}
          {assessment.reasons.length > 0 && <ul>{assessment.reasons.map((reason, i) => <li key={i}>{reason}</li>)}</ul>}
          {assessment.contracts.length > 0 && (
            <Table headings={["Generated contract", "Change"]}>
              {assessment.contracts.map((item) => (
                <tr key={item.path}>
                  <td><ExternalLink url={item.url}>{item.path}</ExternalLink></td>
                  <td>{item.state}</td>
                </tr>
              ))}
            </Table>
          )}
        </>
      )}
    </section>
  );
}

function ChangePlan({ plan, warnings }) {
  return (
    <section className="review-group">
      <h2>Change plan</h2>
      {warnings?.length > 0 && <ul>{warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
      {plan.length === 0 ? <p className="quiet">No linked issues for this preview.</p> : (
        <Table headings={["Specification issue", "State", "Pull requests"]}>
          {plan.map((issue) => (
            <tr key={issue.number}>
              <td>
                <ExternalLink url={issue.url}>#{issue.number} {issue.title}</ExternalLink>
                {issue.summary && <p>{issue.summary}</p>}
                {issue.reason && <p>{issue.reason}</p>}
              </td>
              <td>
                <ExternalLink url={issue.releaseUrl}>{issueStates[issue.state]}</ExternalLink>
                {issue.milestone && <p className="quiet">{issue.milestone}</p>}
              </td>
              <td>
                {issue.pulls.map((pull) => (
                  <p key={pull.number}>
                    <ExternalLink url={pull.url}>#{pull.number}</ExternalLink>{" · "}
                    <ExternalLink url={pull.reviewUrl}>Review</ExternalLink>
                  </p>
                ))}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </section>
  );
}

function ModelChanges({ changes, warning }) {
  const libraries = new Map();
  for (const change of changes) {
    if (!libraries.has(change.library)) libraries.set(change.library, []);
    libraries.get(change.library).push(change);
  }
  return (
    <section className="review-group">
      <h2>Model changes</h2>
      {warning && <p role="alert" className="error">{warning}</p>}
      {!warning && libraries.size === 0 && <p className="quiet">No semantic changes.</p>}
      {Array.from(libraries, ([library, items]) => (
        <details className="card" key={library}>
          <summary>{library} · {items.length} {items.length === 1 ? "change" : "changes"}</summary>
          <DiffCards changes={items} />
        </details>
      ))}
    </section>
  );
}

export function ReleasePreview({ renderDraftNotes }) {
  const [pr, setPr] = useState("");
  const [revision, setRevision] = useState(0);
  const [request, setRequest] = useState({});
  const key = pr + ":" + revision;
  useEffect(() => {
    const controller = new AbortController();
    api("release-preview", { query: pr ? { pr } : undefined, signal: controller.signal })
      .then((report) => {
        if (controller.signal.aborted) return;
        setRequest((previous) => {
          const last = previous.report;
          const changed = previous.choice === pr && last && (
            last.candidate.sha !== report.candidate.sha || last.comparison.sha !== report.comparison.sha
          );
          return { key, report, choice: pr, oldSha: changed ? last.candidate.sha : null };
        });
      })
      .catch((error) => {
        if (!controller.signal.aborted) setRequest((previous) => ({ ...previous, key, error: error.message }));
      });
    return () => controller.abort();
  }, [key, pr]);

  const report = request.report;
  const choices = report?.pullRequests || [];
  const loading = key !== request.key;
  return (
    <main id="main" className="review">
      <div className="model-heading">
        <h1>Release preview</h1>
        <button type="button" onClick={() => setRevision((value) => value + 1)}>Refresh candidate</button>
      </div>
      <label className="field">
        Candidate
        <select value={pr} onChange={(event) => setPr(event.target.value)}>
          <option value="">Integrated edition{report ? " · " + report.edition : ""}</option>
          {pr && !choices.some((pull) => String(pull.number) === pr) && <option value={pr}>Pull request #{pr}</option>}
          {choices.map((pull) => <option key={pull.number} value={pull.number}>#{pull.number} {pull.title}</option>)}
        </select>
      </label>
      {loading ? <p role="status" className="quiet">Loading release preview…</p>
        : request.error ? <p role="alert" className="error">{request.error}</p>
        : report && (
          <>
            <section className="card" aria-label="Preview revisions">
              <p>{report.edition} · {report.branch}</p>
              <p>Published baseline <code>{report.baseline.tag}</code> · <code>{report.baseline.commit}</code></p>
              <p>
                Comparison base · {report.comparison.label}{" "}
                <ExternalLink url={report.comparison.url}><code>{report.comparison.sha}</code></ExternalLink>
              </p>
              <p>Candidate commit <ExternalLink url={report.candidate.url}><code>{report.candidate.sha}</code></ExternalLink></p>
              {report.candidate.pull && <p>
                <ExternalLink url={report.candidate.pull.url}>Pull request #{report.candidate.pull.number}</ExternalLink>
                {" · "}Integration tip <code>{report.integrationSha}</code>
              </p>}
              {request.oldSha && <p role="status">The comparison changed. Evidence from the previous preview at <code>{request.oldSha}</code> is stale.</p>}
            </section>
            <ChangePlan plan={report.plan} warnings={report.recordWarnings} />
            <ModelChanges changes={report.changes} warning={report.diffWarning} />
            <CandidateChecks checks={report.checks} assessment={report.assessment} />
            {renderDraftNotes?.(report.draftNotes, report)}
          </>
        )}
    </main>
  );
}
