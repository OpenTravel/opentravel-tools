import { useEffect, useRef, useState } from "react";

export function ReferenceLinks({ urls }) {
  const links = urls.filter((url) => {
    try {
      return ["http:", "https:"].includes(new URL(url).protocol);
    } catch {
      return false;
    }
  });
  return links.length > 0 && (
    <ul className="reference-list">
      {links.map((url, index) => (
        <li key={index}><a href={url} target="_blank" rel="noopener noreferrer">{url}</a></li>
      ))}
    </ul>
  );
}

export function Table({ headings, children }) {
  return (
    <div className="table-scroll" tabIndex={0} role="region" aria-label={headings[0] + " table"}>
      <table>
        <thead><tr>{headings.map((heading) => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Field({ label, children }) {
  return <label className="field"><span>{label}</span>{children}</label>;
}

export function Check({ children, ...props }) {
  return <label className="check"><input type="checkbox" {...props} />{children}</label>;
}

export function Dialog({ title, submitLabel, onSubmit, onClose, children }) {
  const dialog = useRef(null);
  const submitting = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const element = dialog.current;
    const trigger = document.activeElement;
    element.showModal();
    return () => {
      element.close();
      if (trigger?.isConnected) trigger.focus();
    };
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (submitting.current || !onSubmit) return;
    const values = new FormData(event.currentTarget);
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      const keepOpen = (await onSubmit(values)) === false;
      if (!keepOpen) onClose();
    } catch (error) {
      setError(error.message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return (
    <dialog ref={dialog} aria-labelledby="dialog-title" onCancel={(event) => {
      event.preventDefault();
      if (!submitting.current) onClose();
    }}>
      <h2 id="dialog-title">{title}</h2>
      <form onSubmit={submit}>
        <fieldset disabled={busy}>
          {children}
          {error && <p className="error" role="alert">{error}</p>}
          <div className="actions">
            {onSubmit && <button type="submit" className="primary">{busy ? "Working…" : submitLabel}</button>}
            <button type="button" onClick={onClose}>{onSubmit ? "Cancel" : "Close"}</button>
          </div>
        </fieldset>
      </form>
    </dialog>
  );
}
