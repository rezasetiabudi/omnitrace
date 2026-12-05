import { http, type Query } from "./client";
import type { InventoryItem, Order, OrderListItem, Page, StockBySku } from "./types";

export interface QuarantineBody {
    sku: string;
    location_id: number;
    qty: number;
}

export interface CreateOrderBody {
    channel: "D2C" | "MARKETPLACE" | "POS";
    items: { sku: string; location_id: number; qty: number }[];
}

export interface AdjustStockBody {
    sku: string;
    location_id: number;
    counted_qty: number;
    reason: string;
}

export type OrderAction = "pay" | "allocate" | "fulfill" | "cancel";

export const stockApi = {
    inventory: (query: Query) => http.get<Page<InventoryItem>>("/inventory", query),
    stockBySku: (sku: string) =>
        http.get<StockBySku>(`/stock/${encodeURIComponent(sku)}`),
    quarantine: (body: QuarantineBody) => http.post("/admin/quarantine", body),
    // counted_qty is the physical count (a target), so repeating it is harmless.
    adjustStock: (body: AdjustStockBody) =>
        http.post<{ previous_on_hand: number; on_hand: number }>("/admin/inventory/adjust", body),
    // buffer_qty is a target value, so repeating the request is harmless.
    setOnlineBuffer: (body: { sku: string; location_id: number; buffer_qty: number }) =>
        http.post<{ previous_buffer: number; online_buffer: number; restored_order_ids: number[] }>(
            "/admin/inventory/online-buffer", body,
        ),
    releaseQuarantine: (body: QuarantineBody) =>
        http.post("/admin/release-quarantine", body),

    orders: (query: Query) => http.get<Page<OrderListItem>>("/orders", query),
    order: (id: number) => http.get<Order>(`/orders/${id}`),
    // The Idempotency-Key is required by the backend: the same key sent twice
    // returns the same order instead of reserving stock again.
    createOrder: (body: CreateOrderBody, idempotencyKey: string) =>
        http.post<Order>("/orders", body, { "Idempotency-Key": idempotencyKey }),
    orderAction: (id: number, action: OrderAction) =>
        http.post<Order>(`/orders/${id}/${action}`),
    needsCompensation: () => http.get<Order[]>("/admin/orders/needs-compensation"),
    expireStaleOrders: () =>
        http.post<{ expired: number }>("/admin/expire-stale-orders"),
};
