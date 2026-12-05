<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { FormControl, Select } from "frappe-ui";
import { useRoute, useRouter } from "vue-router";
import { catalogApi } from "@/api/catalog";
import { serialApi } from "@/api/serial";
import type { Distributor, Serial } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { formatDateTime } from "@/utils/format";

const route = useRoute();
const router = useRouter();

// The Batches page links here with ?batch_id=..., so it is read as the initial filter.
const list = usePagedList(serialApi.serials, {
    batch_id: typeof route.query.batch_id === "string" ? route.query.batch_id : "",
    status: "",
    level: "",
    parent_code: "",
    allocated_distributor_id: "",
    code_prefix: "",
});

const distributors = ref<Distributor[]>([]);
onMounted(async () => {
    distributors.value = await catalogApi.distributors();
});

const statusOptions = ["", "PRODUCED", "IN_WAREHOUSE", "DISTRIBUTED", "SOLD", "CLAIMED"].map((s) => ({
    label: s || "Semua status",
    value: s,
}));
const levelOptions = ["", "PALLET", "CARTON", "UNIT"].map((l) => ({ label: l || "Semua level", value: l }));
const distributorOptions = computed(() => [
    { label: "Semua distributor", value: "" },
    ...distributors.value.map((d) => ({ label: d.name, value: d.id })),
]);

const columns: Column[] = [
    { key: "code", label: "Kode" },
    { key: "level", label: "Level", width: "7rem" },
    { key: "status", label: "Status", width: "9rem" },
    { key: "batch_id", label: "Batch", width: "10rem" },
    { key: "allocated_distributor_id", label: "Distributor", width: "10rem" },
    { key: "updated_at", label: "Diperbarui", width: "12rem" },
];

const distributorName = (id: number | null) => distributors.value.find((d) => d.id === id)?.name ?? "-";
const openSerial = (row: Serial) => router.push(`/serials/${encodeURIComponent(row.code)}`);
</script>

<template>
    <PageLayout title="Serial" subtitle="Pallet, karton, dan unit" :error="list.error.value">
        <div class="flex flex-wrap items-end gap-3">
            <div class="w-44"><FormControl v-model="list.filters.batch_id" label="Batch" /></div>
            <div class="w-44"><Select v-model="list.filters.status" :options="statusOptions" label="Status" /></div>
            <div class="w-40"><Select v-model="list.filters.level" :options="levelOptions" label="Level" /></div>
            <div class="w-52">
                <Select v-model="list.filters.allocated_distributor_id" :options="distributorOptions" label="Distributor" />
            </div>
            <div class="w-52"><FormControl v-model="list.filters.parent_code" label="Parent code" /></div>
            <div class="w-44"><FormControl v-model="list.filters.code_prefix" label="Awalan kode" /></div>
        </div>

        <DataTable
            :columns="columns"
            :rows="list.items.value"
            :row-key="(s: Serial) => s.code"
            :loading="list.loading.value"
            clickable
            @row-click="openSerial"
        >
            <template #cell-status="{ row }"><StatusBadge :status="row.status" /></template>
            <template #cell-allocated_distributor_id="{ row }">{{ distributorName(row.allocated_distributor_id) }}</template>
            <template #cell-updated_at="{ row }">{{ formatDateTime(row.updated_at) }}</template>
        </DataTable>
        <PaginationBar v-model:offset="list.offset.value" :total="list.total.value" :limit="PAGE_SIZE" />
    </PageLayout>
</template>
