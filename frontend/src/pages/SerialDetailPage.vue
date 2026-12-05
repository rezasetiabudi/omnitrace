<script setup lang="ts">
import { ref } from "vue";
import { Button, LoadingText, toast } from "frappe-ui";
import { serialApi } from "@/api/serial";
import type { ScanEvent, Serial } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useAction } from "@/composables/useAction";
import { useLoader } from "@/composables/useLoader";
import { formatDateTime } from "@/utils/format";

const props = defineProps<{ code: string }>();

const { data, loading, error } = useLoader(() => serialApi.serialDetail(props.code));

const childColumns: Column[] = [
    { key: "code", label: "Kode" },
    { key: "level", label: "Level", width: "7rem" },
    { key: "status", label: "Status", width: "9rem" },
];
const scanColumns: Column[] = [
    { key: "scanned_at", label: "Waktu", width: "12rem" },
    { key: "source", label: "Sumber", width: "9rem" },
    { key: "result", label: "Hasil", width: "9rem" },
    { key: "region_code", label: "Region", width: "6rem" },
    { key: "reason", label: "Catatan" },
];

// The signed QR payload is what a printed hologram would carry.
const qr = ref("");
const qrAction = useAction();
async function showQr(): Promise<void> {
    await qrAction.run(async () => {
        qr.value = (await serialApi.qr(props.code)).qr;
    }, "QR dibuat");
}
async function copyQr(): Promise<void> {
    await navigator.clipboard.writeText(qr.value);
    toast.success("QR disalin");
}
</script>

<template>
    <PageLayout :title="code" subtitle="Detail serial dan jejak distribusi" :error="error">
        <template #actions>
            <Button label="Kembali" icon-left="lucide-arrow-left" route="/serials" />
            <Button label="Scan serial ini" :route="`/scan?code=${encodeURIComponent(code)}`" />
        </template>

        <LoadingText v-if="loading && !data" />
        <template v-if="data">
            <div class="flex flex-wrap items-center gap-6">
                <div><p class="text-p-sm text-ink-gray-5">Status</p><StatusBadge :status="data.serial.status" /></div>
                <div><p class="text-p-sm text-ink-gray-5">Level</p><p>{{ data.serial.level }}</p></div>
                <div>
                    <p class="text-p-sm text-ink-gray-5">Batch</p>
                    <router-link :to="`/serials?batch_id=${data.serial.batch_id}`" class="underline underline-offset-2 hover:text-ink-gray-7">
                        {{ data.serial.batch_id }}
                    </router-link>
                </div>
                <div><p class="text-p-sm text-ink-gray-5">Distributor</p><p>{{ data.distributor?.name ?? "-" }}</p></div>
                <div><p class="text-p-sm text-ink-gray-5">Diperbarui</p><p>{{ formatDateTime(data.serial.updated_at) }}</p></div>
            </div>

            <section v-if="data.ancestors.length" class="text-p-sm">
                <span class="text-ink-gray-5">Hierarki: </span>
                <template v-for="a in data.ancestors" :key="a.code">
                    <router-link :to="`/serials/${a.code}`" class="underline underline-offset-2 hover:text-ink-gray-7">
                        {{ a.code }} ({{ a.level }})
                    </router-link>
                    <span class="mx-1 text-ink-gray-4">›</span>
                </template>
                <b>{{ data.serial.code }}</b>
            </section>

            <section class="card space-y-3 p-5">
                <h2 class="section-title">QR bertanda tangan</h2>
                <Button v-if="!qr" label="Tampilkan QR" :loading="qrAction.loading.value" @click="showQr" />
                <div v-else class="space-y-2">
                    <code class="block break-all rounded bg-surface-gray-2 p-2 text-p-sm">{{ qr }}</code>
                    <div class="flex gap-2">
                        <Button label="Salin" @click="copyQr" />
                        <Button label="Buka halaman verifikasi" :route="`/verify/${qr}`" />
                        <Button label="Tautan publik" icon-left="lucide-external-link" href="/p/verify" />
                    </div>
                </div>
            </section>

            <section v-if="data.children_count > 0" class="space-y-2">
                <h2 class="section-title">
                    Isi langsung ({{ data.children.length }} dari {{ data.children_count }})
                </h2>
                <DataTable
                    :columns="childColumns"
                    :rows="data.children"
                    :row-key="(s: Serial) => s.code"
                    clickable
                    @row-click="(s: Serial) => $router.push(`/serials/${s.code}`)"
                >
                    <template #cell-status="{ row }"><StatusBadge :status="row.status" /></template>
                </DataTable>
            </section>

            <section class="space-y-3">
                <h2 class="section-title">Scan terakhir</h2>
                <DataTable
                    :columns="scanColumns"
                    :rows="data.recent_scans"
                    :row-key="(e: ScanEvent) => e.id"
                    empty-text="Belum pernah di-scan."
                >
                    <template #cell-scanned_at="{ row }">{{ formatDateTime(row.scanned_at) }}</template>
                    <template #cell-result="{ row }"><StatusBadge :status="row.result" /></template>
                </DataTable>
            </section>
        </template>
    </PageLayout>
</template>
