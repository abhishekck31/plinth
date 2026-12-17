/** Thin fetch wrapper: same-origin cookie session plus the CSRF header the API asks for on writes. */

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail: unknown = null,
  ) {
    super(message);
  }
}

function messageFrom(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string")
    return detail.message;
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string; loc?: unknown[] } | undefined;
    if (first?.msg) {
      const field = first.loc?.slice(-1)[0];
      const name = String(field ?? "").replace(/_/g, " ");
      return name && name !== "body"
        ? `${name[0]!.toUpperCase()}${name.slice(1)}: ${first.msg.replace(/^Value error, /, "")}`
        : first.msg;
    }
  }
  if (status === 0) return "Can't reach the server. Check your connection.";
  return `The server answered ${status}.`;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const h = new Headers(headers);
  const method = (rest.method ?? "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") h.set("X-Plinth-CSRF", "1");
  let body = rest.body;
  if (json !== undefined) {
    h.set("Content-Type", "application/json");
    body = JSON.stringify(json);
  }
  let res: Response;
  try {
    res = await fetch(path, { ...rest, method, headers: h, body, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, messageFrom(null, 0));
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  const data: unknown = type.includes("json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
    throw new ApiError(res.status, messageFrom(detail, res.status), detail);
  }
  return data as T;
}
