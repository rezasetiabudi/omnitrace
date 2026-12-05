<script setup lang="ts">
import { computed } from "vue";
import { Button, LoadingText } from "frappe-ui";
import { catalogApi } from "@/api/catalog";
import type { Anomaly, LeakageReport, StockRow } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import Pill from "@/components/Pill.vue";
import StatCard from "@/components/StatCard.vue";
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
    { key: "region_code", label: "Region", width: "5rem" },
    { key: "scanned_units", label: "Di-scan", width: "5.5rem", align: "right" },
    { key: "leaked_units", label: "Bocor", width: "5rem", align: "right" },
    { key: "leakage_pct", label: "Bocor %", width: "5.5rem", align: "right" },
];

const stockKey = (r: StockRow) => `${r.location_id}-${r.sku}`;
const anomalyKey = (a: Anomaly, i: number) => `${a.serial_code}-${a.scanned_at}-${i}`;
const leakageKey = (l: LeakageReport) => l.distributor;
</script>

<template>
    <PageLayout title="Command Center" subtitle="Ringkasan stok, alert, dan scan mencurigakan" :error="error">
        <template #actions><Button label="Muat ulang" icon-left="lucide-refresh-cw" @click="reload" /></template>

        <LoadingText v-if="loading && !data" />
        <template v-if="data">
            <div class="grid grid-cols-2 gap-5 xl:grid-cols-4">
                <StatCard label="Total ATP" :value="totalAtp" hint="Siap dijual di semua lokasi" icon="lucide-boxes" />
                <StatCard
                    label="Alert stok"
                    :value="data.alerts.length"
                    hint="Di bawah minimum atau DOI rendah"
                    icon="lucide-triangle-alert"
                    :tone="data.alerts.length ? 'danger' : 'default'"
                />
                <StatCard label="Dalam karantina" :value="totalQuarantine" hint="Tidak bisa dijual" icon="lucide-shield" />
                <StatCard
                    label="Kebocoran tertinggi"
                    :value="`${worstLeakage}%`"
                    hint="Distributor dengan unit keluar region"
                    icon="lucide-route"
                    :tone="worstLeakage > 0 ? 'danger' : 'default'"
                />
            </div>

            <section v-if="data.alerts.length" class="space-y-2">
                <h2 class="section-title">Alert stok</h2>
                <div
                    v-for="alert in data.alerts"
                    :key="`${alert.type}-${alert.location_id}-${alert.sku}`"
                    class="card flex items-center gap-3 px-4 py-3"
                >
                    <Pill :label="alert.type === 'BELOW_MIN_STOCK' ? 'Di bawah minimum' : 'DOI rendah'" tone="red" />
                    <span class="text-sm text-ink-gray-8">{{ alert.message }}</span>
                </div>
            </section>

            <section class="space-y-3">
                <h2 class="section-title">Stok per lokasi</h2>
                <DataTable :columns="stockColumns" :rows="data.locations" :row-key="stockKey" />
            </section>

            <div class="grid gap-6 xl:grid-cols-2">
                <section class="space-y-3">
                    <h2 class="section-title">Scan mencurigakan terbaru</h2>
                    <DataTable
                        :columns="anomalyColumns"
                        :rows="data.distribution_anomalies.recent"
                        :row-key="anomalyKey"
                        empty-text="Belum ada scan mencurigakan."
                    >
                        <template #cell-serial_code="{ row }">
                            <router-link :to="`/serials/${row.serial_code}`" class="underline underline-offset-2 hover:text-ink-gray-7">
                                {{ row.serial_code }}
                            </router-link>
                        </template>
                        <template #cell-scanned_at="{ row }">{{ formatDateTime(row.scanned_at) }}</template>
                    </DataTable>
                </section>
                <section class="space-y-3">
                    <h2 class="section-title">Kebocoran per distributor</h2>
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
