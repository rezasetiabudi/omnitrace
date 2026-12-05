import { ApiError } from "@/api/client";

export function errorMessage(e: unknown): string {
    if (e instanceof ApiError) return e.message;
    return e instanceof Error ? e.message : "Terjadi kesalahan";
}

export function formatDateTime(value: string | null | undefined): string {
    if (!value) return "-";
    return new Date(value).toLocaleString("id-ID", {
        dateStyle: "medium",
        timeStyle: "short",
    });
}

// Number inputs give "" when empty; the API wants null/undefined, not 0.
export function toNumberOrNull(value: string | number | null | undefined): number | null {
    if (value === "" || value === null || value === undefined) return null;
    const n = Number(value);
    return Number.isNaN(n) ? null : n;
}

type Theme = "gray" | "blue" | "green" | "amber" | "red" | "violet";

// One place to decide which status gets which color, so "red" always means
// "needs attention" on every page.
const STATUS_THEMES: Record<string, Theme> = {
    // orders
    CREATED: "gray",
    PAID: "blue",
    ALLOCATED: "violet",
    FULFILLED: "green",
    CANCELLED: "gray",
    EXPIRED: "amber",
    NEEDS_COMPENSATION: "red",
    // serials
    PRODUCED: "gray",
    IN_WAREHOUSE: "blue",
    DISTRIBUTED: "violet",
    SOLD: "green",
    CLAIMED: "green",
    // scan results
    ACCEPTED: "green",
    REJECTED: "red",
    SUSPICIOUS: "red",
    UNKNOWN: "amber",
    // verdicts
    ASLI: "green",
    MENCURIGAKAN: "red",
    "TIDAK DIKENAL": "amber",
};

export function statusTheme(status: string): Theme {
    return STATUS_THEMES[status] ?? "gray";
}
