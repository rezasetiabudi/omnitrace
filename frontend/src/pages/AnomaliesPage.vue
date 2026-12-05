<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, FormControl, LoadingText, Select, TabButtons } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import { serialApi } from "@/api/serial";
import type { Anomaly, Distributor, LeakageReport, ScanEvent } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useLoader } from "@/composables/useLoader";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { errorMessage, formatDateTime } from "@/utils/format";

const view = ref<"anomalies" | "events" | "leakage">("anomalies");
const tabs = [
    { value: "anomalies", label: "Anomali" },
    { value: "events", label: "Semua scan" },
    { value: "leakage", label: "Laporan kebocoran" },
];

// --- Anomalies (suspicious scans, newest first) ---
const anomalies = useLoader(serialApi.anomalies);
const anomalyColumns: Column[] = [
    { key: "serial_code", label: "Serial" },
    { key: "scanned_at", label: "Waktu", width: "12rem" },
    { key: "source", label: "Sumber", width: "9rem" },
    { key: "region_code", label: "Region", width: "6rem" },
    { key: "reason", label: "Alasan" },
];

// --- All scan events with filters ---
const events = usePagedList(serialApi.scanEvents, { serial_code: "", result: "", source: "", region_code: "" });
const resultOptions = ["", "ACCEPTED", "REJECTED", "SUSPICIOUS", "UNKNOWN"].map((r) => ({ label: r || "Semua hasil", value: r }));
const sourceOptions = ["", "FACTORY", "WAREHOUSE", "DISTRIBUTOR", "CASHIER", "CONSUMER"].map((s) => ({
    label: s || "Semua sumber",
    value: s,
}));
const eventColumns: Column[] = [
    { key: "scanned_at", label: "Waktu", width: "12rem" },
    { key: "serial_code", label: "Serial" },
    { key: "source", label: "Sumber", width: "9rem" },
    { key: "result", label: "Hasil", width: "9rem" },
    { key: "region_code", label: "Region", width: "6rem" },
    { key: "reason", label: "Catatan" },
];

// --- Leakage report per distributor (gray-market) ---
const distributors = ref<Distributor[]>([]);
const distributorId = ref<string | number>("");
const report = ref<LeakageReport | null>(null);
const reportLoading = ref(false);
const reportError = ref("");
onMounted(async () => {
    distributors.value = await catalogApi.distributors();
});
const distributorOptions = computed(() =>
    distributors.value.map((d) => ({ label: `${d.name} (${d.region_code})`, value: d.id })),
);

async function loadReport(): Promise<void> {
    reportLoading.value = true;
    reportError.value = "";
    report.value = null;
    try {
        report.value = await serialApi.leakageReport(Number(distributorId.value));
    } catch (e) {
        reportError.value = errorMessage(e);
    } finally {
        reportLoading.value = false;
    }
}
</script>

<template>
    <PageLayout title="Anomali" subtitle="Scan mencurigakan dan kebocoran antar region" :error="view === 'anomalies' ? anomalies.error.value : events.error.value">
        <TabButtons v-model="view" :options="tabs" />

        <template v-if="view === 'anomalies'">
            <DataTable
                :columns="anomalyColumns"
                :rows="anomalies.data.value ?? []"
                :row-key="(a: Anomaly, i: number) => `${a.serial_code}-${a.scanned_at}-${i}`"
                :loading="anomalies.loading.value"
                empty-text="Belum ada anomali."
            >
                <template #cell-serial_code="{ row }">
                    <router-link :to="`/serials/${row.serial_code}`" class="underline underline-offset-2 hover:text-ink-gray-7">
                        {{ row.serial_code }}
                    </router-link>
                </template>
                <template #cell-scanned_at="{ row }">{{ formatDateTime(row.scanned_at) }}</template>
            </DataTable>
        </template>

        <template v-else-if="view === 'events'">
            <div class="flex flex-wrap items-end gap-3">
                <div class="w-56"><FormControl v-model="events.filters.serial_code" label="Kode serial" /></div>
                <div class="w-44"><Select v-model="events.filters.result" :options="resultOptions" label="Hasil" /></div>
                <div class="w-44"><Select v-model="events.filters.source" :options="sourceOptions" label="Sumber" /></div>
                <div class="w-36"><FormControl v-model="events.filters.region_code" label="Region" /></div>
            </div>
            <DataTable
                :columns="eventColumns"
                :rows="events.items.value"
                :row-key="(e: ScanEvent) => e.id"
                :loading="events.loading.value"
            >
                <template #cell-scanned_at="{ row }">{{ formatDateTime(row.scanned_at) }}</template>
                <template #cell-result="{ row }"><StatusBadge :status="row.result" /></template>
            </DataTable>
            <PaginationBar v-model:offset="events.offset.value" :total="events.total.value" :limit="PAGE_SIZE" />
        </template>

        <template v-else>
            <div class="flex items-end gap-3">
                <div class="w-72"><Select v-model="distributorId" :options="distributorOptions" label="Distributor" placeholder="Pilih distributor" /></div>
                <Button label="Lihat laporan" :disabled="distributorId === ''" @click="loadReport" />
            </div>
            <LoadingText v-if="reportLoading" />
            <p v-if="reportError" class="text-p-sm text-ink-red-4">{{ reportError }}</p>
            <div v-if="report" class="grid max-w-2xl grid-cols-2 gap-4 sm:grid-cols-4">
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Distributor</p>
                    <p class="font-semibold">{{ report.distributor }}</p>
                    <p class="text-p-sm text-ink-gray-5">{{ report.region_code }}</p>
                </div>
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Unit di-scan</p>
                    <p class="text-2xl font-semibold">{{ report.scanned_units }}</p>
                </div>
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Unit bocor</p>
                    <p class="text-2xl font-semibold">{{ report.leaked_units }}</p>
                </div>
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Kebocoran</p>
                    <p class="text-2xl font-semibold" :class="report.leakage_pct > 0 ? 'text-ink-red-4' : ''">
                        {{ report.leakage_pct }}%
                    </p>
                </div>
            </div>
        </template>
    </PageLayout>
</template>
