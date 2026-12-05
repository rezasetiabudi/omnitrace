<script setup lang="ts">
import { computed } from "vue";
import { Badge, Button, LoadingText } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import type { Anomaly, LeakageReport, StockRow } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import { useLoader } from "@/composables/useLoader";
import { formatDateTime } from "@/utils/format";

const { data, loading, error, reload } = useLoader(catalogApi.commandCenter);

const totalAtp = computed(() =>
    Object.values(data.value?.totals_by_sku ?? {}).reduce((sum, t) => sum + t.atp, 0),
);
const totalQuarantine = computed(() =>
    Object.values(data.value?.totals_by_sku ?? {}).reduce((sum, t) => sum + t.quarantine, 0),
);
const worstLeakage = computed(() =>
    Math.max(0, ...(data.value?.distribution_anomalies.leakage_by_distributor ?? []).map((l) => l.leakage_pct)),
);

const stockColumns: Column[] = [
    { key: "location", label: "Lokasi" },
    { key: "sku", label: "SKU", width: "9rem" },
    { key: "on_hand", label: "On hand", width: "6rem", align: "right" },
    { key: "reserved", label: "Reserved", width: "6rem", align: "right" },
    { key: "quarantine", label: "Karantina", width: "6rem", align: "right" },
    { key: "atp", label: "ATP", width: "5rem", align: "right" },
    { key: "days_of_inventory", label: "DOI (hari)", width: "7rem", align: "right" },
];
const anomalyColumns: Column[] = [
    { key: "serial_code", label: "Serial" },
    { key: "scanned_at", label: "Waktu", width: "11rem" },
    { key: "reason", label: "Alasan" },
];
const leakageColumns: Column[] = [
    { key: "distributor", label: "Distributor" },
    { key: "region_code", label: "Region", width: "6rem" },
    { key: "scanned_units", label: "Di-scan", width: "6rem", align: "right" },
    { key: "leaked_units", label: "Bocor", width: "6rem", align: "right" },
    { key: "leakage_pct", label: "Bocor %", width: "6rem", align: "right" },
];

const stockKey = (r: StockRow) => `${r.location_id}-${r.sku}`;
const anomalyKey = (a: Anomaly, i: number) => `${a.serial_code}-${a.scanned_at}-${i}`;
const leakageKey = (l: LeakageReport) => l.distributor;
</script>

<template>
    <PageLayout title="Command Center" subtitle="Ringkasan stok, alert, dan anomali distribusi" :error="error">
        <template #actions><Button label="Muat ulang" icon-left="lucide-refresh-cw" @click="reload" /></template>

        <LoadingText v-if="loading && !data" />
        <template v-if="data">
            <div class="grid grid-cols-2 gap-4 lg:grid-cols-4">
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Total ATP</p>
                    <p class="text-2xl font-semibold">{{ totalAtp }}</p>
                </div>
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Alert stok</p>
                    <p class="text-2xl font-semibold" :class="data.alerts.length ? 'text-ink-red-4' : ''">
                        {{ data.alerts.length }}
                    </p>
                </div>
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Dalam karantina</p>
                    <p class="text-2xl font-semibold">{{ totalQuarantine }}</p>
                </div>
                <div class="rounded-lg border border-outline-gray-1 p-4">
                    <p class="text-p-sm text-ink-gray-5">Kebocoran tertinggi</p>
                    <p class="text-2xl font-semibold" :class="worstLeakage > 0 ? 'text-ink-red-4' : ''">
                        {{ worstLeakage }}%
                    </p>
                </div>
            </div>

            <section v-if="data.alerts.length" class="space-y-2">
                <h2 class="font-medium">Alert stok</h2>
                <div
                    v-for="alert in data.alerts"
                    :key="`${alert.type}-${alert.location_id}-${alert.sku}`"
                    class="flex items-center gap-3 rounded-lg border border-outline-gray-1 p-3"
                >
                    <Badge
                        :label="alert.type === 'BELOW_MIN_STOCK' ? 'Di bawah minimum' : 'DOI rendah'"
                        theme="red"
                    />
                    <span class="text-p-sm">{{ alert.message }}</span>
                </div>
            </section>

            <section class="space-y-2">
                <h2 class="font-medium">Stok per lokasi</h2>
                <DataTable :columns="stockColumns" :rows="data.locations" :row-key="stockKey" />
            </section>

            <div class="grid gap-4 xl:grid-cols-2">
                <section class="space-y-2">
                    <h2 class="font-medium">Anomali terbaru</h2>
                    <DataTable
                        :columns="anomalyColumns"
                        :rows="data.distribution_anomalies.recent"
                        :row-key="anomalyKey"
                        empty-text="Belum ada anomali."
                    >
                        <template #cell-serial_code="{ row }">
                            <router-link :to="`/serials/${row.serial_code}`" class="underline underline-offset-2 hover:text-ink-gray-7">
                                {{ row.serial_code }}
                            </router-link>
                        </template>
                        <template #cell-scanned_at="{ row }">{{ formatDateTime(row.scanned_at) }}</template>
                    </DataTable>
                </section>
                <section class="space-y-2">
                    <h2 class="font-medium">Kebocoran per distributor</h2>
                    <DataTable
                        :columns="leakageColumns"
                        :rows="data.distribution_anomalies.leakage_by_distributor"
                        :row-key="leakageKey"
                    />
                </section>
            </div>
        </template>
    </PageLayout>
</template>
