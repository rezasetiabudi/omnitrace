<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, FormControl, Select, toast } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import type { Location } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import Pill from "@/components/Pill.vue";
import { useKasirSync } from "@/composables/useKasirSync";
import { formatDateTime } from "@/utils/format";
import { clearSynced, type QueuedTxn, type QueueStatus } from "@/utils/offlineQueue";

const sync = useKasirSync();

// Outlets and SKUs are cached on the device: a cashier who opens the page
// while offline still needs to pick an outlet and a product.
const CACHE_KEY = "omnitrace-kasir-catalog";
const outlets = ref<Location[]>([]);
const skus = ref<string[]>([]);
const catalogNote = ref("");
onMounted(async () => {
    try {
        [outlets.value, skus.value] = await Promise.all([catalogApi.locations({ type: "OUTLET" }), catalogApi.skus()]);
        localStorage.setItem(CACHE_KEY, JSON.stringify({ outlets: outlets.value, skus: skus.value }));
    } catch {
        const cached = JSON.parse(localStorage.getItem(CACHE_KEY) ?? "null");
        if (cached) {
            outlets.value = cached.outlets;
            skus.value = cached.skus;
            catalogNote.value = "Daftar gerai dan SKU dari cache perangkat.";
        } else {
            catalogNote.value = "Belum ada cache. Buka halaman ini sekali dalam keadaan online.";
        }
    }
});

const outletId = ref<string | number>("");
const outletOptions = computed(() => outlets.value.map((o) => ({ label: o.name, value: o.id })));
const skuOptions = computed(() => skus.value.map((s) => ({ label: s, value: s })));

// --- Cart ---
interface CartLine {
    sku: string;
    qty: number;
    serial_qr: string | null;
}
const cart = ref<CartLine[]>([]);
const draft = ref({ sku: "", qty: "1", serial_qr: "" });
const cartColumns: Column[] = [
    { key: "sku", label: "SKU" },
    { key: "qty", label: "Qty", width: "6rem", align: "right" },
    { key: "serial_qr", label: "QR serial" },
    { key: "remove", label: "", width: "6rem", align: "right" },
];

function addLine(): void {
    const qr = draft.value.serial_qr.trim();
    // One hologram is one unit, so a scanned unit is always quantity 1.
    const qty = qr ? 1 : Number(draft.value.qty);
    if (!draft.value.sku || !Number.isInteger(qty) || qty < 1) {
        toast.error("Pilih SKU dan isi jumlah yang valid");
        return;
    }
    cart.value.push({ sku: draft.value.sku, qty, serial_qr: qr || null });
    draft.value = { sku: draft.value.sku, qty: "1", serial_qr: "" };
}

const checkingOut = ref(false);
async function checkout(): Promise<void> {
    const outlet = outlets.value.find((o) => o.id === Number(outletId.value));
    if (!outlet || cart.value.length === 0) return;
    checkingOut.value = true;
    try {
        const txn: QueuedTxn = {
            client_txn_id: crypto.randomUUID(),
            outlet_id: outlet.id,
            outlet_name: outlet.name,
            occurred_at: new Date().toISOString(),
            items: cart.value.map((l) => ({ ...l })),
            status: "PENDING",
            server_status: null,
            note: null,
            attempts: 0,
        };
        cart.value = [];
        // The sale is saved on the device first. Sending is a separate, repeatable step.
        await sync.enqueue(txn);
        toast.success(sync.online.value ? "Transaksi dicatat dan dikirim" : "Transaksi disimpan di perangkat");
    } finally {
        checkingOut.value = false;
    }
}

// --- Queue ---
const queueColumns: Column[] = [
    { key: "occurred_at", label: "Waktu", width: "12rem" },
    { key: "outlet_name", label: "Gerai", width: "12rem" },
    { key: "items", label: "Item" },
    { key: "status", label: "Status", width: "10rem" },
    { key: "note", label: "Catatan" },
];
const STATUS: Record<QueueStatus, { label: string; tone: "amber" | "green" | "red" }> = {
    PENDING: { label: "Menunggu kirim", tone: "amber" },
    SYNCED: { label: "Terkirim", tone: "green" },
    CONFLICT: { label: "Konflik stok", tone: "red" },
};
function itemsText(t: QueuedTxn): string {
    return t.items.map((i) => `${i.sku} x${i.qty}${i.serial_qr ? " (QR)" : ""}`).join(", ");
}
async function clearDone(): Promise<void> {
    await clearSynced();
    await sync.reload();
}
</script>

<template>
    <PageLayout title="Kasir Offline" subtitle="Simulasi perangkat kasir: transaksi disimpan di perangkat dan dikirim saat online">
        <template #actions>
            <Pill :label="sync.online.value ? 'Online' : 'Offline'" :tone="sync.online.value ? 'green' : 'red'" />
            <Button
                :label="sync.forcedOffline.value ? 'Kembali online' : 'Simulasi offline'"
                :icon-left="sync.forcedOffline.value ? 'lucide-wifi' : 'lucide-wifi-off'"
                @click="sync.forcedOffline.value = !sync.forcedOffline.value"
            />
        </template>

        <section class="card space-y-4 p-5">
            <h2 class="section-title">Transaksi baru</h2>
            <p v-if="catalogNote" class="text-p-sm text-ink-amber-4">{{ catalogNote }}</p>
            <div class="flex flex-wrap items-end gap-3">
                <div class="w-56"><Select v-model="outletId" :options="outletOptions" label="Gerai" placeholder="Pilih gerai" /></div>
                <div class="w-48"><Select v-model="draft.sku" :options="skuOptions" label="SKU" placeholder="Pilih SKU" /></div>
                <div class="w-24"><FormControl v-model="draft.qty" type="number" label="Qty" :disabled="!!draft.serial_qr.trim()" /></div>
                <div class="min-w-64 flex-1"><FormControl v-model="draft.serial_qr" label="QR serial (opsional)" placeholder="tempel hasil scan hologram" /></div>
                <Button label="Tambah" icon-left="lucide-plus" @click="addLine" />
            </div>

            <DataTable :columns="cartColumns" :rows="cart" :row-key="(_: CartLine, i: number) => i" empty-text="Keranjang kosong">
                <template #cell-serial_qr="{ row }">{{ row.serial_qr ? `${row.serial_qr.slice(0, 28)}...` : "-" }}</template>
                <template #cell-remove="{ row }">
                    <Button variant="ghost" icon="lucide-x" @click="cart.splice(cart.indexOf(row), 1)" />
                </template>
            </DataTable>
            <div class="flex justify-end">
                <Button theme="blue" variant="solid" label="Bayar dan catat" icon-left="lucide-banknote" :loading="checkingOut" :disabled="!outletId || cart.length === 0" @click="checkout" />
            </div>
        </section>

        <section class="card space-y-3 p-5">
            <div class="flex flex-wrap items-center justify-between gap-3">
                <div>
                    <h2 class="section-title">Antrean di perangkat</h2>
                    <p class="text-p-sm text-ink-gray-5">
                        {{ sync.pendingCount.value }} menunggu kirim. Transaksi yang sama selalu dikirim dengan ID yang sama, jadi
                        pengiriman ulang tidak mengurangi stok dua kali.
                    </p>
                </div>
                <div class="flex items-center gap-3">
                    <label class="flex items-center gap-2 text-p-sm text-ink-gray-6">
                        <input v-model="sync.loseNextResponse.value" type="checkbox" />
                        Buang respons berikutnya
                    </label>
                    <Button label="Kirim sekarang" icon-left="lucide-send" :loading="sync.syncing.value" :disabled="!sync.online.value || sync.pendingCount.value === 0" @click="sync.syncNow" />
                    <Button variant="ghost" label="Bersihkan yang terkirim" @click="clearDone" />
                </div>
            </div>
            <p v-if="sync.message.value" class="text-p-sm text-ink-amber-4">{{ sync.message.value }}</p>
            <DataTable :columns="queueColumns" :rows="sync.queue.value" :row-key="(t: QueuedTxn) => t.client_txn_id" empty-text="Belum ada transaksi di perangkat">
                <template #cell-occurred_at="{ row }">{{ formatDateTime(row.occurred_at) }}</template>
                <template #cell-items="{ row }">{{ itemsText(row) }}</template>
                <template #cell-status="{ row }"><Pill :label="STATUS[row.status as QueueStatus].label" :tone="STATUS[row.status as QueueStatus].tone" /></template>
                <template #cell-note="{ row }">{{ row.note ?? "-" }}</template>
            </DataTable>
        </section>
    </PageLayout>
</template>
