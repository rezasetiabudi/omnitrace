<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, Dialog, FormControl, Select } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import { posApi } from "@/api/pos";
import type { Location, PosTransaction } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import Pill from "@/components/Pill.vue";
import { useAction } from "@/composables/useAction";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { formatDateTime } from "@/utils/format";

const list = usePagedList(posApi.transactions, { outlet_id: "", conflict_flag: "" });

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

const columns: Column[] = [
    { key: "client_txn_id", label: "ID transaksi", width: "14rem" },
    { key: "outlet_name", label: "Outlet", width: "12rem" },
    { key: "items", label: "Item" },
    { key: "occurred_at", label: "Terjadi", width: "12rem" },
    { key: "synced_at", label: "Disinkron", width: "12rem" },
    { key: "conflict_flag", label: "Konflik", width: "7rem" },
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
</script>

<template>
    <PageLayout title="POS" subtitle="Transaksi kasir dari sinkronisasi offline" :error="list.error.value">
        <template #actions>
            <Button theme="blue" variant="solid" label="Simulasi sync" icon-left="lucide-refresh-cw" @click="openSync" />
        </template>

        <div class="filter-bar">
            <div class="w-56"><Select v-model="list.filters.outlet_id" :options="outletOptions" label="Outlet" /></div>
            <div class="w-44"><Select v-model="list.filters.conflict_flag" :options="conflictOptions" label="Konflik" /></div>
        </div>

        <DataTable :columns="columns" :rows="list.items.value" :row-key="(t: PosTransaction) => t.id" :loading="list.loading.value">
            <template #cell-items="{ row }">{{ itemsText(row) }}</template>
            <template #cell-occurred_at="{ row }">{{ formatDateTime(row.occurred_at) }}</template>
            <template #cell-synced_at="{ row }">{{ formatDateTime(row.synced_at) }}</template>
            <template #cell-conflict_flag="{ row }">
                <Pill v-if="row.conflict_flag" label="Konflik" tone="red" :title="row.conflict_note ?? ''" />
                <span v-else class="text-ink-gray-4">-</span>
            </template>
        </DataTable>
        <PaginationBar v-model:offset="list.offset.value" :total="list.total.value" :limit="PAGE_SIZE" />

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
