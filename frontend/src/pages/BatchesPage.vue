<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, Dialog, FormControl, Select } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import { serialApi } from "@/api/serial";
import type { Batch } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import Pill from "@/components/Pill.vue";
import { useAction } from "@/composables/useAction";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { formatDateTime, statusTheme } from "@/utils/format";

const list = usePagedList(serialApi.batches, { sku: "" });
const skus = ref<string[]>([]);
onMounted(async () => {
    skus.value = await catalogApi.skus();
});
const skuOptions = computed(() => [
    { label: "Semua SKU", value: "" },
    ...skus.value.map((s) => ({ label: s, value: s })),
]);

const columns: Column[] = [
    { key: "id", label: "Batch", width: "12rem" },
    { key: "sku", label: "SKU", width: "9rem" },
    { key: "mfg_location", label: "Lokasi produksi" },
    { key: "produced_at", label: "Diproduksi", width: "12rem" },
    { key: "serial_counts", label: "Unit per status" },
    { key: "actions", label: "", width: "9rem" },
];

// Only statuses that have units are shown; five "0" pills would hide the signal.
function statusCounts(batch: Batch): [string, number][] {
    return Object.entries(batch.serial_counts).filter(([, n]) => n > 0);
}

// --- Create batch ---
const createOpen = ref(false);
const form = ref({ id: "", sku: "", mfg_location: "" });
const creating = useAction();

async function submitCreate(): Promise<void> {
    const ok = await creating.run(() => serialApi.createBatch(form.value), "Batch dibuat");
    if (ok) {
        createOpen.value = false;
        form.value = { id: "", sku: "", mfg_location: "" };
        await list.reload();
    }
}

// --- Generate serials (pallet → carton → unit) ---
const generateOpen = ref(false);
const generateTarget = ref<Batch | null>(null);
const gen = ref({ pallets: "1", cartons_per_pallet: "2", units_per_carton: "5" });
const generating = useAction();

const totalUnits = computed(
    () => Number(gen.value.pallets) * Number(gen.value.cartons_per_pallet) * Number(gen.value.units_per_carton),
);

function openGenerate(batch: Batch): void {
    generateTarget.value = batch;
    generateOpen.value = true;
}

async function submitGenerate(): Promise<void> {
    if (!generateTarget.value) return;
    const batchId = generateTarget.value.id;
    const body = {
        pallets: Number(gen.value.pallets),
        cartons_per_pallet: Number(gen.value.cartons_per_pallet),
        units_per_carton: Number(gen.value.units_per_carton),
    };
    const ok = await generating.run(
        () => serialApi.generate(batchId, body),
        (r) => `${r.pallets} pallet, ${r.cartons} karton, ${r.units} unit dibuat`,
    );
    if (ok) {
        generateOpen.value = false;
        await list.reload();
    }
}
</script>

<template>
    <PageLayout title="Batch" subtitle="Batch produksi dan pembuatan serial" :error="list.error.value">
        <template #actions>
            <Button theme="blue" variant="solid" label="Batch baru" icon-left="lucide-plus" @click="createOpen = true" />
        </template>

        <div class="w-52"><Select v-model="list.filters.sku" :options="skuOptions" label="SKU" /></div>

        <DataTable :columns="columns" :rows="list.items.value" :row-key="(b: Batch) => b.id" :loading="list.loading.value">
            <template #cell-produced_at="{ row }">{{ formatDateTime(row.produced_at) }}</template>
            <template #cell-serial_counts="{ row }">
                <div class="flex flex-wrap gap-1.5">
                    <Pill
                        v-for="[status, n] in statusCounts(row)"
                        :key="status"
                        :label="`${n} ${status.replace('_', ' ').toLowerCase()}`"
                        :tone="statusTheme(status)"
                    />
                    <span v-if="statusCounts(row).length === 0" class="text-ink-gray-5">Belum ada serial</span>
                </div>
            </template>
            <template #cell-actions="{ row }">
                <div class="flex gap-1">
                    <Button size="sm" label="Generate" @click="openGenerate(row)" />
                    <Button size="sm" variant="ghost" label="Serial" :route="`/serials?batch_id=${row.id}`" />
                </div>
            </template>
        </DataTable>
        <PaginationBar v-model:offset="list.offset.value" :total="list.total.value" :limit="PAGE_SIZE" />

        <Dialog v-model="createOpen" title="Batch baru" size="sm">
            <template #default>
                <div class="space-y-3">
                    <FormControl v-model="form.id" label="ID batch" placeholder="mis. B-2026-001" />
                    <FormControl v-model="form.sku" label="SKU" />
                    <FormControl v-model="form.mfg_location" label="Lokasi produksi" />
                </div>
            </template>
            <template #actions>
                <Button
                    theme="blue" variant="solid"
                    label="Simpan"
                    :loading="creating.loading.value"
                    :disabled="!form.id || !form.sku || !form.mfg_location"
                    @click="submitCreate"
                />
            </template>
        </Dialog>

        <Dialog v-model="generateOpen" :title="`Generate serial: ${generateTarget?.id ?? ''}`" size="sm">
            <template #default>
                <div class="space-y-3">
                    <FormControl v-model="gen.pallets" type="number" label="Jumlah pallet (maks 100)" />
                    <FormControl v-model="gen.cartons_per_pallet" type="number" label="Karton per pallet (maks 100)" />
                    <FormControl v-model="gen.units_per_carton" type="number" label="Unit per karton (maks 100)" />
                    <p class="text-p-sm text-ink-gray-5">Total unit: {{ totalUnits || 0 }}</p>
                </div>
            </template>
            <template #actions>
                <Button theme="blue" variant="solid" label="Generate" :loading="generating.loading.value" @click="submitGenerate" />
            </template>
        </Dialog>
    </PageLayout>
</template>
