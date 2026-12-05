import { http, type Query } from "./client";
import type { HeldClaim, LoyaltyClaim, Page, PosAffectedOrder, PosTransaction } from "./types";

export interface PosSyncBody {
    outlet_id: number;
    transactions: {
        client_txn_id: string;
        occurred_at: string;
        items: { sku: string; qty: number; serial_qr?: string | null }[];
    }[];
}

export interface ClaimBody {
    qr: string;
    account_id: string;
    lat?: number | null;
    lng?: number | null;
    region_code?: string | null;
}

export const posApi = {
    transactions: (query: Query) =>
        http.get<Page<PosTransaction>>("/pos/transactions", query),
    // The result shape per transaction is defined by the sync service, so it is
    // kept loose here and only displayed, never branched on.
    // Online orders that lost their stock to this cashier transaction.
    affectedOrders: (id: number) =>
        http.get<PosAffectedOrder[]>(`/pos/transactions/${id}/orders`),
    resolve: (id: number, note: string) =>
        http.post<{ id: number; resolved_at: string }>(`/pos/transactions/${id}/resolve`, {
            note: note || null,
        }),
    sync: (body: PosSyncBody) =>
        http.post<{ results: Record<string, unknown>[] }>("/pos/sync", body),
};

export const loyaltyApi = {
    claims: (query: Query) => http.get<Page<LoyaltyClaim>>("/loyalty/claims", query),
    points: (accountId: string) =>
        http.get<Record<string, unknown>>(
            `/loyalty/accounts/${encodeURIComponent(accountId)}/points`,
        ),
    heldClaims: (query: Query) => http.get<Page<HeldClaim>>("/loyalty/held-claims", query),
    reviewHeld: (id: number, decision: "approve" | "reject", note: string) =>
        http.post<HeldClaim>(`/loyalty/held-claims/${id}/${decision}`, { note: note || null }),
    claim: (body: ClaimBody) =>
        http.post<{
            serial_code: string;
            account_id: string;
            points: number;
            already_claimed_by_you: boolean;
        }>("/loyalty/claim", body),
};
