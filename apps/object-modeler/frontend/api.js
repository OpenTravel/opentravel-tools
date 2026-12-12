let workspaceToken = null;

export function setWorkspaceToken(token) {
  workspaceToken = token || null;
}

export async function api(route, { query, body, signal } = {}) {
  const url = "/api/" + route + (query ? "?" + new URLSearchParams(query) : "");
  const response = await fetch(url, {
    signal,
    ...(body === undefined ? {} : {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(workspaceToken ? { "X-Modeler-Workspace": workspaceToken } : {}),
      },
      body: JSON.stringify(body),
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "The Modeler could not finish the operation.");
  }
  return data;
}
