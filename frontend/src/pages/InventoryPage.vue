<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, Dialog, FormControl, Select } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import { stockApi } from "@/api/stock";
import type { InventoryItem, Location, StockBySku } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import Pill from "@/components/Pill.vue";
import { useAction } from "@/composables/useAction";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { errorMessage } from "@/utils/format";

const list = usePagedList(stockApi.inventory, {
    sku: "",
    location_id: "",
    region_code: "",
    low_stock: "",
});

const skus = ref<string[]>([]);
const locations = ref<Location[]>([]);
onMounted(async () => {
    [skus.value, locations.value] = await Promise.all([catalogApi.skus(), catalogApi.locations()]);
});

const skuOptions = computed(() => [
    { label: "Semua SKU", value: "" },
    ...skus.value.map((s) => ({ label: s, value: s })),
]);
const locationOptions = computed(() => [
    { label: "Semua lokasi", value: "" },
    ...locations.value.map((l) => ({ label: `${l.name} (${l.type})`, value: l.id })),
]);
const lowStockOptions = [
    { label: "Semua", value: "" },
    { label: "Stok rendah saja", value: "true" },
];

const columns: Column[] = [
    { key: "sku", label: "SKU", width: "9rem" },
    { key: "location", label: "Lokasi" },
    { key: "on_hand", label: "On hand", width: "6rem", align: "right" },
    { key: "reserved", label: "Reserved", width: "6rem", align: "right" },
    { key: "quarantine", label: "Karantina", width: "6rem", align: "right" },
    { key: "available", label: "Available", width: "6rem", align: "right" },
    { key: "online_buffer", label: "Buffer online", width: "8rem", align: "right" },
    { key: "min_stock", label: "Min", width: "5rem", align: "right" },
    { key: "actions", label: "Aksi", width: "17rem" },
];

// --- Quarantine dialog: the same form handles "hold" and "release" ---
const dialogOpen = ref(false);
const dialogMode = ref<"quarantine" | "release">("quarantine");
const target = ref<InventoryItem | null>(null);
const qty = ref("1");
const action = useAction();

function openDialog(item: InventoryItem, mode: "quarantine" | "release"): void {
    target.value = item;
    dialogMode.value = mode;
    qty.value = "1";
    dialogOpen.value = true;
}

async function submitQuarantine(): Promise<void> {
    if (!target.value) return;
    const body = { sku: target.value.sku, location_id: target.value.location.id, qty: Number(qty.value) };
    const call = dialogMode.value === "quarantine" ? stockApi.quarantine : stockApi.releaseQuarantine;
    const ok = await action.run(
        () => call(body),
        dialogMode.value === "quarantine" ? "Stok dikarantina" : "Karantina dilepas",
    );
    if (ok) {
        dialogOpen.value = false;
        await list.reload();
    }
}

// --- Online buffer: units online orders must leave on the shelf ---
const bufferOpen = ref(false);
const bufferTarget = ref<InventoryItem | null>(null);
const bufferQty = ref("0");
function openBuffer(item: InventoryItem): void {
    bufferTarget.value = item;
    bufferQty.value = String(item.online_buffer);
    bufferOpen.value = true;
}
async function submitBuffer(): Promise<void> {
    if (!bufferTarget.value) return;
    const ok = await action.run(
        () => stockApi.setOnlineBuffer({
            sku: bufferTarget.value!.sku,
            location_id: bufferTarget.value!.location.id,
            buffer_qty: Number(bufferQty.value),
        }),
        (r) => r.restored_order_ids.length
            ? `Buffer disimpan, ${r.restored_order_ids.length} order dipulihkan`
            : "Buffer disimpan",
    );
    if (ok) {
        bufferOpen.value = false;
        await list.reload();
    }
}

// --- ATP lookup (GET /stock/{sku}) ---
const atpSku = ref("");
const atp = ref<StockBySku | null>(null);
const atpError = ref("");
async function lookupAtp(): Promise<void> {
    atpError.value = "";
    atp.value = null;
    try {
        atp.value = await stockApi.stockBySku(atpSku.value);
    } catch (e) {
        atpError.value = errorMessage(e);
    }
}
</script>

<template>
    <PageLayout title="Stok" subtitle="Stok per SKU dan lokasi" :error="list.error.value">
        <div class="filter-bar">
            <div class="w-48"><Select v-model="list.filters.sku" :options="skuOptions" label="SKU" /></div>
            <div class="w-56">
                <Select v-model="list.filters.location_id" :options="locationOptions" label="Lokasi" />
            </div>
            <div class="w-48">
                <FormControl v-model="list.filters.region_code" label="Region" placeholder="mis. JKT" />
            </div>
            <div class="w-48">
                <Select v-model="list.filters.low_stock" :options="lowStockOptions" label="Filter" />
            </div>
        </div>

        <DataTable :columns="columns" :rows="list.items.value" :row-key="(r: InventoryItem) => r.id" :loading="list.loading.value">
            <template #cell-location="{ row }">
                {{ row.location.name }} <span class="ml-1 text-ink-gray-5">· {{ row.location.region_code }}</span>
            </template>
            <template #cell-available="{ row }">
                <Pill :label="String(row.available)" :tone="row.available < row.min_stock ? 'red' : 'green'" />
            </template>
            <template #cell-actions="{ row }">
                <div class="flex gap-1">
                    <Button size="sm" label="Karantina" @click="openDialog(row, 'quarantine')" />
                    <Button size="sm" variant="ghost" label="Lepas" :disabled="row.quarantine === 0" @click="openDialog(row, 'release')" />
                    <Button size="sm" variant="ghost" label="Buffer" @click="openBuffer(row)" />
                </div>
            </template>
        </DataTable>
        <PaginationBar v-model:offset="list.offset.value" :total="list.total.value" :limit="PAGE_SIZE" />

        <section class="card space-y-3 p-5">
            <h2 class="section-title">Cek ATP per SKU</h2>
            <div class="flex items-end gap-3">
                <div class="w-56"><FormControl v-model="atpSku" label="SKU" placeholder="mis. SKU-001" /></div>
                <Button label="Cek" :disabled="!atpSku" @click="lookupAtp" />
            </div>
            <p v-if="atpError" class="text-p-sm text-ink-red-4">{{ atpError }}</p>
            <div v-if="atp" class="text-p-sm">
                <p>
                    ATP total <b>{{ atp.sku }}</b>: <b>{{ atp.atp_total }}</b>
                </p>
                <ul class="mt-1 list-disc pl-5 text-ink-gray-6">
                    <li v-for="loc in atp.locations" :key="loc.location_id">
                        Lokasi #{{ loc.location_id }}: on hand {{ loc.on_hand }}, reserved {{ loc.reserved }},
                        karantina {{ loc.quarantine }}, ATP {{ loc.atp }}
                    </li>
                </ul>
            </div>
        </section>

        <Dialog v-model="bufferOpen" title="Buffer stok online" size="sm">
            <template #default>
                <p v-if="bufferTarget" class="mb-3 text-p-sm text-ink-gray-6">
                    {{ bufferTarget.sku }} @ {{ bufferTarget.location.name }}. Order online tidak boleh mengambil unit di bawah
                    jumlah ini, supaya pembeli di toko tetap terlayani. Kasir tidak dibatasi buffer.
                </p>
                <FormControl v-model="bufferQty" type="number" label="Jumlah buffer" />
            </template>
            <template #actions>
                <Button theme="blue" variant="solid" label="Simpan" :loading="action.loading.value" :disabled="bufferQty === '' || Number(bufferQty) < 0" @click="submitBuffer" />
            </template>
        </Dialog>

        <Dialog
            v-model="dialogOpen"
            :title="dialogMode === 'quarantine' ? 'Karantina stok' : 'Lepas karantina'"
            size="sm"
        >
            <template #default>
                <p v-if="target" class="mb-3 text-p-sm text-ink-gray-6">
                    {{ target.sku }} @ {{ target.location.name }}
                </p>
                <FormControl v-model="qty" type="number" label="Jumlah" />
            </template>
            <template #actions>
                <Button theme="blue" variant="solid" label="Simpan" :loading="action.loading.value" :disabled="Number(qty) < 1" @click="submitQuarantine" />
            </template>
        </Dialog>
    </PageLayout>
</template>
