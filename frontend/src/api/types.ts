// Mirrors the backend response models. Kept by hand (not generated) so a
// reviewer can compare it with app/*/router.py side by side.

export interface Page<T> {
    items: T[];
    total: number;
    limit: number;
    offset: number;
}

export interface Location {
    id: number;
    name: string;
    type: string;
    region_code: string;
}

export interface Distributor {
    id: number;
    name: string;
    region_code: string;
}

export interface InventoryItem {
    id: number;
    sku: string;
    location: Location;
    on_hand: number;
    reserved: number;
    quarantine: number;
    available: number;
    min_stock: number;
    online_buffer: number;
    sellable_online: number;
}

export interface StockBySku {
    sku: string;
    atp_total: number;
    locations: {
        location_id: number;
        on_hand: number;
        reserved: number;
        quarantine: number;
        atp: number;
    }[];
}

export interface OrderListItem {
    id: number;
    channel: string;
    status: string;
    created_at: string;
    expires_at: string;
    note: string | null;
    item_count: number;
    total_qty: number;
}

export interface OrderItem {
    sku: string;
    location_id: number;
    qty: number;
}

export interface Order {
    id: number;
    channel: string;
    status: string;
    expires_at: string;
    items: OrderItem[];
    // Set by cancel/expire: D2C orders that got their stock back automatically.
    restored_order_ids?: number[];
}

export interface Batch {
    id: string;
    sku: string;
    produced_at: string;
    mfg_location: string;
    serial_counts: Record<string, number>;
}

export interface Serial {
    code: string;
    level: string;
    status: string;
    parent_code: string | null;
    batch_id: string;
    allocated_distributor_id: number | null;
    updated_at: string;
}

export interface ScanEvent {
    id: number;
    serial_code: string;
    scanned_at: string;
    lat: number | null;
    lng: number | null;
    region_code: string | null;
    source: string;
    actor: string | null;
    result: string;
    reason: string | null;
}

export interface SerialDetail {
    serial: Serial;
    distributor: Distributor | null;
    ancestors: Serial[];
    children: Serial[];
    children_count: number;
    recent_scans: ScanEvent[];
}

export interface Anomaly {
    serial_code: string;
    scanned_at: string;
    region_code: string | null;
    source: string;
    reason: string;
}

export interface LeakageReport {
    distributor: string;
    region_code: string;
    scanned_units: number;
    leaked_units: number;
    leakage_pct: number;
    min_sample: number;
    low_sample: boolean;
}

export interface StockAlert {
    type: string;
    location_id: number;
    sku: string;
    message: string;
}

export interface StockRow {
    location_id: number;
    location: string;
    type: string;
    region_code: string;
    sku: string;
    on_hand: number;
    reserved: number;
    quarantine: number;
    atp: number;
    min_stock: number;
    avg_daily_sales: number;
    days_of_inventory: number | null;
}

export interface CommandCenter {
    locations: StockRow[];
    totals_by_sku: Record<
        string,
        { on_hand: number; reserved: number; quarantine: number; atp: number }
    >;
    alerts: StockAlert[];
    distribution_anomalies: {
        recent: Anomaly[];
        leakage_by_distributor: LeakageReport[];
    };
}

export interface PosTransaction {
    id: number;
    client_txn_id: string;
    outlet_id: number;
    outlet_name: string;
    items: { sku: string; qty: number; serial_qr?: string | null }[];
    occurred_at: string;
    synced_at: string;
    conflict_flag: boolean;
    conflict_note: string | null;
    resolved_at: string | null;
    resolution_note: string | null;
}

export interface PosAffectedOrder {
    id: number;
    channel: string;
    status: string;
    items: OrderItem[];
}

export interface LoyaltyClaim {
    id: number;
    serial_code: string;
    account_id: string;
    points: number;
    claimed_at: string;
}

export interface HeldClaim {
    id: number;
    serial_code: string;
    account_id: string;
    reason: string;
    status: "PENDING" | "APPROVED" | "REJECTED";
    created_at: string;
    resolved_at: string | null;
    resolution_note: string | null;
}

export interface Verdict {
    verdict: "ASLI" | "MENCURIGAKAN" | "TIDAK DIKENAL";
    reason: string;
}
