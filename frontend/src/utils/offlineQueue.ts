// Local queue of cashier transactions, stored in IndexedDB so it survives a
// page reload or a browser restart while the network is down. Plain browser
// API on purpose: no dependency, and the whole storage contract fits in this file.

export type QueueStatus = "PENDING" | "SYNCED" | "CONFLICT";

export interface QueuedTxn {
    // Generated on the device. The server treats it as the idempotency key,
    // so resending the same record can never charge or deduct twice.
    client_txn_id: string;
    outlet_id: number;
    outlet_name: string;
    occurred_at: string;
    items: { sku: string; qty: number; serial_qr: string | null }[];
    status: QueueStatus;
    // Last server answer (APPLIED, DUPLICATE, CONFLICT, FAILED) and any notes.
    server_status: string | null;
    note: string | null;
    attempts: number;
}

const DB_NAME = "omnitrace-kasir";
const STORE = "queue";

function openDb(): Promise<IDBDatabase> {
    return new Promise((resolve, reject) => {
        const request = indexedDB.open(DB_NAME, 1);
        request.onupgradeneeded = () => {
            request.result.createObjectStore(STORE, { keyPath: "client_txn_id" });
        };
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
}

async function withStore<T>(
    mode: IDBTransactionMode,
    action: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
    const db = await openDb();
    try {
        return await new Promise<T>((resolve, reject) => {
            const request = action(db.transaction(STORE, mode).objectStore(STORE));
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    } finally {
        db.close();
    }
}

export async function listQueue(): Promise<QueuedTxn[]> {
    const rows = await withStore("readonly", (s) => s.getAll() as IDBRequest<QueuedTxn[]>);
    return rows.sort((a, b) => b.occurred_at.localeCompare(a.occurred_at));
}

export async function saveTxn(txn: QueuedTxn): Promise<void> {
    await withStore("readwrite", (s) => s.put(txn));
}

export async function clearSynced(): Promise<void> {
    const rows = await listQueue();
    for (const row of rows) {
        if (row.status === "SYNCED") {
            await withStore("readwrite", (s) => s.delete(row.client_txn_id));
        }
    }
}
