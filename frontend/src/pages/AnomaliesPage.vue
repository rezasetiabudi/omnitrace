<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, FormControl, LoadingText, Select, TabButtons } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import { serialApi } from "@/api/serial";
import type { Anomaly, Distributor, LeakageReport, ScanEvent } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatCard from "@/components/StatCard.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useLoader } from "@/composables/useLoader";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { errorMessage, formatDateTime } from "@/utils/format";

const view = ref<"anomalies" | "events" | "leakage">("anomalies");
const tabs = [
    { value: "anomalies", label: "Scan mencurigakan" },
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
    <PageLayout title="Scan Mencurigakan" subtitle="Pemantauan scan yang tidak wajar dan kebocoran antar wilayah" :error="view === 'anomalies' ? anomalies.error.value : events.error.value">
        <TabButtons v-model="view" :options="tabs" />

        <template v-if="view === 'anomalies'">
            <DataTable
                :columns="anomalyColumns"
                :rows="anomalies.data.value ?? []"
                :row-key="(a: Anomaly, i: number) => `${a.serial_code}-${a.scanned_at}-${i}`"
                :loading="anomalies.loading.value"
                empty-text="Belum ada scan mencurigakan."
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
            <div class="filter-bar">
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
            <div v-if="report" class="grid grid-cols-2 gap-5 xl:grid-cols-4">
                <StatCard label="Distributor" :value="report.distributor" :hint="`Region ${report.region_code}`" icon="lucide-truck" />
                <StatCard label="Unit di-scan" :value="report.scanned_units" icon="lucide-scan-line" />
                <StatCard label="Unit bocor" :value="report.leaked_units" icon="lucide-route" :tone="report.leaked_units > 0 ? 'danger' : 'default'" />
                <StatCard
                    label="Kebocoran"
                    :value="`${report.leakage_pct}%`"
                    :hint="report.low_sample ? `Sampel kecil (minimal ${report.min_sample} unit), belum bisa dijadikan dasar tindakan` : undefined"
                    icon="lucide-percent"
                    :tone="report.low_sample ? 'default' : report.leakage_pct > 0 ? 'danger' : 'default'"
                />
            </div>
        </template>
    </PageLayout>
</template>
