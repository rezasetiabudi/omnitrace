import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ApiError } from "@/api/client";
import { posApi } from "@/api/pos";
import { listQueue, saveTxn, type QueuedTxn } from "@/utils/offlineQueue";

const BATCH_LIMIT = 500; // same cap as the server's /pos/sync

interface SyncResult {
    client_txn_id: string;
    status: string;
    notes?: string[];
    error?: string;
}

// The cashier device: a local queue plus a sender that is safe to repeat.
// "Offline" is simulated by a switch (nothing is sent while it is on), and the
// real browser offline state is respected too.
export function useKasirSync() {
    const queue = ref<QueuedTxn[]>([]);
    const forcedOffline = ref(false);
    const browserOnline = ref(navigator.onLine);
    const syncing = ref(false);
    const message = ref("");
    // Demo switch: the server applies the next batch but the answer is thrown
    // away, like a connection dropping at the worst moment.
    const loseNextResponse = ref(false);

    const online = computed(() => browserOnline.value && !forcedOffline.value);
    const pendingCount = computed(() => queue.value.filter((t) => t.status === "PENDING").length);

    async function reload(): Promise<void> {
        queue.value = await listQueue();
    }

    async function enqueue(txn: QueuedTxn): Promise<void> {
        await saveTxn(txn);
        await reload();
        if (online.value) await syncNow();
    }

    async function applyResults(sent: QueuedTxn[], results: SyncResult[]): Promise<void> {
        const byId = new Map(results.map((r) => [r.client_txn_id, r]));
        for (const txn of sent) {
            const r = byId.get(txn.client_txn_id);
            if (!r) continue;
            txn.attempts += 1;
            txn.server_status = r.status;
            if (r.status === "APPLIED") {
                txn.status = "SYNCED";
                txn.note = null;
            } else if (r.status === "DUPLICATE") {
                // The server already had it (an earlier answer was lost): done, not an error.
                txn.status = "SYNCED";
                txn.note = "Sudah pernah diterima server, tidak dihitung dua kali";
            } else if (r.status === "CONFLICT") {
                txn.status = "CONFLICT";
                txn.note = (r.notes ?? []).join(" | ");
            } else {
                txn.status = "PENDING"; // FAILED: stays queued, safe to resend
                txn.note = r.error ?? "Gagal diproses, akan dikirim ulang";
            }
            await saveTxn(txn);
        }
    }

    async function syncNow(): Promise<void> {
        if (syncing.value || !online.value) return;
        syncing.value = true;
        message.value = "";
        try {
            const pending = queue.value
                .filter((t) => t.status === "PENDING")
                .sort((a, b) => a.occurred_at.localeCompare(b.occurred_at));
            const byOutlet = new Map<number, QueuedTxn[]>();
            for (const txn of pending) {
                byOutlet.set(txn.outlet_id, [...(byOutlet.get(txn.outlet_id) ?? []), txn]);
            }
            for (const [outletId, txns] of byOutlet) {
                for (let i = 0; i < txns.length; i += BATCH_LIMIT) {
                    const chunk = txns.slice(i, i + BATCH_LIMIT);
                    const response = await posApi.sync({
                        outlet_id: outletId,
                        transactions: chunk.map((t) => ({
                            client_txn_id: t.client_txn_id,
                            occurred_at: t.occurred_at,
                            items: t.items,
                        })),
                    });
                    if (loseNextResponse.value) {
                        loseNextResponse.value = false;
                        throw new ApiError(0, "NETWORK", "Respons server hilang di jalan (simulasi)");
                    }
                    await applyResults(chunk, response.results as unknown as SyncResult[]);
                }
            }
        } catch (e) {
            // A network failure keeps everything queued; the next attempt resends the same ids.
            message.value =
                e instanceof ApiError && e.status === 0
                    ? `${e.message}. Transaksi tetap di antrean.`
                    : e instanceof Error
                      ? e.message
                      : "Gagal mengirim";
        } finally {
            syncing.value = false;
            await reload();
        }
    }

    const goOnline = () => (browserOnline.value = true);
    const goOffline = () => (browserOnline.value = false);

    // Coming back online (real or simulated) sends the queue by itself.
    watch(online, (now) => {
        if (now) void syncNow();
    });

    onMounted(async () => {
        window.addEventListener("online", goOnline);
        window.addEventListener("offline", goOffline);
        await reload();
        if (online.value) await syncNow();
    });
    onBeforeUnmount(() => {
        window.removeEventListener("online", goOnline);
        window.removeEventListener("offline", goOffline);
    });

    return { queue, online, forcedOffline, syncing, message, loseNextResponse, pendingCount, enqueue, syncNow, reload };
}
