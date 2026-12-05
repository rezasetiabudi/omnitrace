import { http, type Query } from "./client";
import type {
    Anomaly,
    Batch,
    LeakageReport,
    Page,
    ScanEvent,
    Serial,
    SerialDetail,
    Verdict,
} from "./types";

export interface ScanBody {
    qr: string;
    source: "FACTORY" | "WAREHOUSE" | "DISTRIBUTOR" | "CASHIER" | "CONSUMER";
    target_status: "IN_WAREHOUSE" | "DISTRIBUTED" | "SOLD" | "CLAIMED";
    distributor_id?: number | null;
    lat?: number | null;
    lng?: number | null;
    region_code?: string | null;
    actor?: string | null;
}

export interface GenerateBody {
    pallets: number;
    cartons_per_pallet: number;
    units_per_carton: number;
}

export const serialApi = {
    batches: (query: Query) => http.get<Page<Batch>>("/batches", query),
    createBatch: (body: { id: string; sku: string; mfg_location: string }) =>
        http.post<{ id: string; sku: string }>("/batches", body),
    generate: (batchId: string, body: GenerateBody) =>
        http.post<{ pallets: number; cartons: number; units: number }>(
            `/batches/${encodeURIComponent(batchId)}/generate`,
            body,
        ),

    serials: (query: Query) => http.get<Page<Serial>>("/serials", query),
    serialDetail: (code: string) =>
        http.get<SerialDetail>(`/serials/${encodeURIComponent(code)}`),
    qr: (code: string) =>
        http.get<{ code: string; qr: string }>(`/serials/${encodeURIComponent(code)}/qr`),
    scan: (body: ScanBody) =>
        http.post<{ code: string; level: string; status: string }>("/scan", body),
    scanEvents: (query: Query) => http.get<Page<ScanEvent>>("/scan-events", query),

    verify: (qr: string, query?: Query) =>
        http.get<Verdict>(`/verify/${encodeURIComponent(qr)}`, query),
    anomalies: () => http.get<Anomaly[]>("/anomalies"),
    leakageReport: (distributorId: number) =>
        http.get<LeakageReport>(`/distributors/${distributorId}/leakage-report`),
};
