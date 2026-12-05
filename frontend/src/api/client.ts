// Single place that talks HTTP. Pages never call fetch directly, so the
// base URL, error shape and query-string rules live in one file.

export const BASE_URL: string =
    import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
    constructor(
        public status: number,
        public code: string,
        message: string,
    ) {
        super(message);
    }
}

export type Query = Record<string, string | number | boolean | null | undefined>;

interface RequestOptions {
    query?: Query;
    body?: unknown;
    headers?: Record<string, string>;
}

function buildUrl(path: string, query?: Query): string {
    const url = new URL(path, BASE_URL);
    for (const [key, value] of Object.entries(query ?? {})) {
        // Empty filters are dropped so "no filter" never reaches the API as "".
        if (value === undefined || value === null || value === "") continue;
        url.searchParams.set(key, String(value));
    }
    return url.toString();
}

// The backend has two error shapes: domain errors {error, detail: string}
// and FastAPI validation errors {detail: [{loc, msg}]}. Both become one message.
function readError(status: number, payload: unknown): ApiError {
    const data = (payload ?? {}) as { error?: string; detail?: unknown };
    if (Array.isArray(data.detail)) {
        const message = data.detail
            .map((d: { loc?: unknown[]; msg?: string }) =>
                `${(d.loc ?? []).slice(1).join(".")}: ${d.msg ?? ""}`,
            )
            .join("; ");
        return new ApiError(status, "VALIDATION_ERROR", message);
    }
    const message =
        typeof data.detail === "string" ? data.detail : `HTTP ${status}`;
    return new ApiError(status, data.error ?? "ERROR", message);
}

async function request<T>(
    method: "GET" | "POST",
    path: string,
    options: RequestOptions = {},
): Promise<T> {
    let response: Response;
    try {
        response = await fetch(buildUrl(path, options.query), {
            method,
            headers: {
                ...(options.body !== undefined
                    ? { "Content-Type": "application/json" }
                    : {}),
                ...options.headers,
            },
            body:
                options.body !== undefined
                    ? JSON.stringify(options.body)
                    : undefined,
        });
    } catch {
        throw new ApiError(0, "NETWORK", "Tidak bisa menghubungi server API");
    }
    const payload = await response.json().catch(() => null);
    if (!response.ok) throw readError(response.status, payload);
    return payload as T;
}

export const http = {
    get: <T>(path: string, query?: Query) => request<T>("GET", path, { query }),
    post: <T>(
        path: string,
        body?: unknown,
        headers?: Record<string, string>,
    ) => request<T>("POST", path, { body, headers }),
};
