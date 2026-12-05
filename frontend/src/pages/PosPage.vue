<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, Dialog, FormControl, Select } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import { posApi } from "@/api/pos";
import { stockApi } from "@/api/stock";
import type { InventoryItem, Location, PosAffectedOrder, PosTransaction } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import Pill from "@/components/Pill.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useAction } from "@/composables/useAction";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { errorMessage, formatDateTime } from "@/utils/format";

const list = usePagedList(posApi.transactions, { outlet_id: "", conflict_flag: "", resolved: "" });

const outlets = ref<Location[]>([]);
onMounted(async () => {
    outlets.value = await catalogApi.locations({ type: "OUTLET" });
});
const outletOptions = computed(() => [
    { label: "Semua outlet", value: "" },
    ...outlets.value.map((o) => ({ label: o.name, value: o.id })),
]);
const conflictOptions = [
    { label: "Semua", value: "" },
    { label: "Ada konflik", value: "true" },
    { label: "Tanpa konflik", value: "false" },
];

const reviewOptions = [
    { label: "Semua", value: "" },
    { label: "Belum ditinjau", value: "false" },
    { label: "Sudah ditinjau", value: "true" },
];

const columns: Column[] = [
    { key: "client_txn_id", label: "ID transaksi", width: "14rem" },
    { key: "outlet_name", label: "Outlet", width: "12rem" },
    { key: "items", label: "Item" },
    { key: "occurred_at", label: "Terjadi", width: "12rem" },
    { key: "synced_at", label: "Disinkron", width: "12rem" },
    { key: "conflict_flag", label: "Konflik", width: "10rem" },
];

const itemsText = (t: PosTransaction) =>
    t.items.map((i) => `${i.sku} ×${i.qty}${i.serial_qr ? " (serial)" : ""}`).join(", ");

// --- Sync dialog: simulates a cashier device pushing one offline transaction ---
interface ItemDraft {
    sku: string;
    qty: string;
    serial_qr: string;
}
const syncOpen = ref(false);
const outletId = ref<string | number>("");
const draftItems = ref<ItemDraft[]>([{ sku: "", qty: "1", serial_qr: "" }]);
const syncResults = ref<Record<string, unknown>[]>([]);
const syncing = useAction();

const outletPickOptions = computed(() => outlets.value.map((o) => ({ label: o.name, value: o.id })));
const canSync = computed(
    () => outletId.value !== "" && draftItems.value.every((i) => i.sku && Number(i.qty) > 0),
);

function openSync(): void {
    outletId.value = "";
    draftItems.value = [{ sku: "", qty: "1", serial_qr: "" }];
    syncResults.value = [];
    syncOpen.value = true;
}

async function submitSync(): Promise<void> {
    // The key is created once per submit. Sending the same client_txn_id again
    // is how the backend recognises a duplicate sync (idempotent by design).
    const body = {
        outlet_id: Number(outletId.value),
        transactions: [
            {
                client_txn_id: crypto.randomUUID(),
                occurred_at: new Date().toISOString(),
                items: draftItems.value.map((i) => ({
                    sku: i.sku,
                    // A serial means exactly one unit (backend rule).
                    qty: i.serial_qr ? 1 : Number(i.qty),
                    serial_qr: i.serial_qr || null,
                })),
            },
        ],
    };
    const ok = await syncing.run(async () => {
        syncResults.value = (await posApi.sync(body)).results;
    }, "Transaksi tersinkron");
    if (ok) await list.reload();
}

// --- Conflict detail: review, refund lost orders, correct stock ---
const detailOpen = ref(false);
const detail = ref<PosTransaction | null>(null);
const lostOrders = ref<PosAffectedOrder[]>([]);
const stockSku = ref("");
const stockRow = ref<InventoryItem | null>(null);
const counted = ref("");
const adjustReason = ref("");
const reviewNote = ref("");
const detailError = ref("");
const adjusting = useAction();
const refunding = useAction();
const resolving = useAction();

const noteLines = computed(() => (detail.value?.conflict_note ?? "").split(" | ").filter(Boolean));
const skuChoices = computed(() => [...new Set((detail.value?.items ?? []).map((i) => i.sku))].map((s) => ({ label: s, value: s })));

// What the operator should do for each kind of conflict note the sync can write.
function adviceFor(line: string): string {
    if (line.includes("perlu kompensasi")) return "Refund order online yang kalah di bagian \"Order online terdampak\".";
    if (line.includes("stok sistem")) return "Catatan stok tertinggal dari kenyataan. Hitung stok fisik lalu koreksi di bagian \"Koreksi stok\".";
    if (line.includes("tanda tangan QR tidak valid")) return "Hologram tidak sah. Periksa barang dan gerai ini, kemungkinan produk palsu.";
    if (line.includes("tidak diizinkan")) return "Kode sudah terjual sebelumnya. Cek riwayatnya di menu Serial, kemungkinan salah scan atau kode disalin.";
    return "Tinjau transaksi ini lalu tandai selesai.";
}

async function openDetail(row: PosTransaction): Promise<void> {
    if (!row.conflict_flag) return;
    detail.value = row;
    detailError.value = "";
    reviewNote.value = "";
    adjustReason.value = "";
    counted.value = "";
    stockSku.value = row.items[0]?.sku ?? "";
    detailOpen.value = true;
    await Promise.all([loadLostOrders(), loadStock()]);
}

async function loadLostOrders(): Promise<void> {
    if (!detail.value) return;
    try {
        lostOrders.value = await posApi.affectedOrders(detail.value.id);
    } catch (e) {
        detailError.value = errorMessage(e);
    }
}

async function loadStock(): Promise<void> {
    stockRow.value = null;
    if (!detail.value || !stockSku.value) return;
    const page = await stockApi.inventory({ location_id: detail.value.outlet_id, sku: stockSku.value, limit: 1 });
    stockRow.value = page.items[0] ?? null;
}

async function refund(orderId: number): Promise<void> {
    const ok = await refunding.run(
        () => stockApi.orderAction(orderId, "cancel"),
        (r) =>
            r.restored_order_ids?.length
                ? `Order dibatalkan. Order D2C ${r.restored_order_ids.map((id) => `#${id}`).join(", ")} dipulihkan otomatis`
                : "Order dibatalkan, lakukan refund ke pembeli",
    );
    if (ok) await loadLostOrders();
}

async function saveAdjustment(): Promise<void> {
    if (!detail.value) return;
    const body = {
        sku: stockSku.value,
        location_id: detail.value.outlet_id,
        counted_qty: Number(counted.value),
        reason: adjustReason.value.trim(),
    };
    const ok = await adjusting.run(
        () => stockApi.adjustStock(body),
        (r) => `Stok ${body.sku} dikoreksi: ${r.previous_on_hand} menjadi ${r.on_hand}`,
    );
    if (ok) {
        counted.value = "";
        adjustReason.value = "";
        await loadStock();
    }
}

async function markReviewed(): Promise<void> {
    if (!detail.value) return;
    const id = detail.value.id;
    const ok = await resolving.run(() => posApi.resolve(id, reviewNote.value.trim()), "Konflik ditandai sudah ditinjau");
    if (ok) {
        detailOpen.value = false;
        await list.reload();
    }
}
</script>

<template>
    <PageLayout title="POS" subtitle="Transaksi kasir dari sinkronisasi offline" :error="list.error.value">
        <template #actions>
            <Button theme="blue" variant="solid" label="Simulasi sync" icon-left="lucide-refresh-cw" @click="openSync" />
        </template>

        <div class="filter-bar">
            <div class="w-56"><Select v-model="list.filters.outlet_id" :options="outletOptions" label="Outlet" /></div>
            <div class="w-44"><Select v-model="list.filters.conflict_flag" :options="conflictOptions" label="Konflik" /></div>
            <div class="w-44"><Select v-model="list.filters.resolved" :options="reviewOptions" label="Peninjauan" /></div>
        </div>

        <DataTable :columns="columns" :rows="list.items.value" :row-key="(t: PosTransaction) => t.id" :loading="list.loading.value" clickable @row-click="openDetail">
            <template #cell-items="{ row }">{{ itemsText(row) }}</template>
            <template #cell-occurred_at="{ row }">{{ formatDateTime(row.occurred_at) }}</template>
            <template #cell-synced_at="{ row }">{{ formatDateTime(row.synced_at) }}</template>
            <template #cell-conflict_flag="{ row }">
                <Pill v-if="row.conflict_flag && row.resolved_at" label="Sudah ditinjau" tone="green" :title="row.resolution_note ?? ''" />
                <Pill v-else-if="row.conflict_flag" label="Perlu ditinjau" tone="red" :title="row.conflict_note ?? ''" />
                <span v-else class="text-ink-gray-4">-</span>
            </template>
        </DataTable>
        <PaginationBar v-model:offset="list.offset.value" :total="list.total.value" :limit="PAGE_SIZE" />


        <Dialog v-model="detailOpen" title="Konflik transaksi POS" size="xl">
            <template #default>
                <div v-if="detail" class="space-y-5 text-p-sm">
                    <div>
                        <p class="font-medium">{{ detail.outlet_name }} · {{ formatDateTime(detail.occurred_at) }}</p>
                        <p class="text-ink-gray-5">{{ detail.client_txn_id }} · {{ itemsText(detail) }}</p>
                    </div>
                    <p v-if="detailError" class="text-ink-red-4">{{ detailError }}</p>

                    <section class="space-y-2">
                        <h3 class="section-title">Penyebab dan tindakan</h3>
                        <div v-for="line in noteLines" :key="line" class="rounded-lg border border-outline-gray-1 p-3">
                            <p>{{ line }}</p>
                            <p class="mt-1 text-ink-gray-5">{{ adviceFor(line) }}</p>
                        </div>
                    </section>

                    <section class="space-y-2">
                        <h3 class="section-title">Order online terdampak</h3>
                        <p v-if="!lostOrders.length" class="text-ink-gray-5">Tidak ada order online yang kalah oleh transaksi ini.</p>
                        <div v-for="o in lostOrders" :key="o.id" class="flex items-center justify-between gap-3 rounded-lg border border-outline-gray-1 p-3">
                            <div>
                                <router-link :to="`/orders/${o.id}`" class="underline underline-offset-2">Order #{{ o.id }}</router-link>
                                <span class="ml-2 text-ink-gray-5">{{ o.channel }} · {{ o.items.map((i) => `${i.sku} ×${i.qty}`).join(", ") }}</span>
                            </div>
                            <div class="flex items-center gap-2">
                                <StatusBadge :status="o.status" />
                                <Button v-if="o.status === 'NEEDS_COMPENSATION'" theme="blue" variant="solid" label="Refund & batalkan" :loading="refunding.loading.value" @click="refund(o.id)" />
                            </div>
                        </div>
                    </section>

                    <section v-if="!detail.resolved_at" class="space-y-2">
                        <h3 class="section-title">Koreksi stok</h3>
                        <div class="flex flex-wrap items-end gap-3">
                            <div class="w-44"><Select v-model="stockSku" :options="skuChoices" label="SKU" @update:model-value="loadStock" /></div>
                            <div class="w-40"><FormControl v-model="counted" type="number" label="Hasil hitung fisik" /></div>
                            <div class="min-w-56 flex-1"><FormControl v-model="adjustReason" label="Alasan" placeholder="mis. stok opname 5 Des" /></div>
                            <Button label="Simpan koreksi" :loading="adjusting.loading.value" :disabled="counted === '' || Number(counted) < 0 || adjustReason.trim().length < 3" @click="saveAdjustment" />
                        </div>
                        <p v-if="stockRow" class="text-ink-gray-5">
                            Stok di sistem: {{ stockRow.on_hand }} (dipesan {{ stockRow.reserved }}, karantina {{ stockRow.quarantine }}).
                            Hasil hitung tidak boleh di bawah {{ stockRow.reserved + stockRow.quarantine }}.
                        </p>
                    </section>

                    <section class="space-y-2">
                        <h3 class="section-title">Peninjauan</h3>
                        <template v-if="detail.resolved_at">
                            <p>Ditinjau pada {{ formatDateTime(detail.resolved_at) }}. {{ detail.resolution_note ?? "" }}</p>
                        </template>
                        <template v-else>
                            <FormControl v-model="reviewNote" label="Catatan peninjauan (opsional)" placeholder="mis. stok sudah dihitung dan dikoreksi" />
                            <Button theme="blue" variant="solid" label="Tandai sudah ditinjau" :loading="resolving.loading.value" @click="markReviewed" />
                        </template>
                    </section>
                </div>
            </template>
        </Dialog>

        <Dialog v-model="syncOpen" title="Simulasi sync kasir" size="lg">
            <template #default>
                <div class="space-y-3">
                    <Select v-model="outletId" :options="outletPickOptions" label="Outlet" placeholder="Pilih outlet" />
                    <div v-for="(item, index) in draftItems" :key="index" class="flex items-end gap-2">
                        <div class="flex-1"><FormControl v-model="item.sku" label="SKU" /></div>
                        <div class="w-20"><FormControl v-model="item.qty" type="number" label="Qty" :disabled="!!item.serial_qr" /></div>
                        <div class="flex-1"><FormControl v-model="item.serial_qr" label="QR serial (opsional)" /></div>
                        <Button variant="ghost" icon="lucide-x" :disabled="draftItems.length === 1" @click="draftItems.splice(index, 1)" />
                    </div>
                    <Button label="Tambah item" icon-left="lucide-plus" @click="draftItems.push({ sku: '', qty: '1', serial_qr: '' })" />
                    <pre v-if="syncResults.length" class="overflow-x-auto rounded bg-surface-gray-2 p-3 text-p-sm">{{ JSON.stringify(syncResults, null, 2) }}</pre>
                </div>
            </template>
            <template #actions>
                <Button theme="blue" variant="solid" label="Kirim" :loading="syncing.loading.value" :disabled="!canSync" @click="submitSync" />
            </template>
        </Dialog>
    </PageLayout>
</template>
