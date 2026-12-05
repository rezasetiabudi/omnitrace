<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, FormControl, Select } from "frappe-ui";
import { useRoute } from "vue-router";
import { catalogApi } from "@/api/catalog";
import { serialApi, type ScanBody } from "@/api/serial";
import type { Distributor } from "@/api/types";
import PageLayout from "@/components/PageLayout.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useAction } from "@/composables/useAction";
import { toNumberOrNull } from "@/utils/format";

const route = useRoute();

const form = ref({
    qr: "",
    source: "WAREHOUSE" as ScanBody["source"],
    target_status: "IN_WAREHOUSE" as ScanBody["target_status"],
    distributor_id: "" as string | number,
    region_code: "",
    lat: "",
    lng: "",
    actor: "",
});
const result = ref<{ code: string; level: string; status: string } | null>(null);
const action = useAction();
const distributors = ref<Distributor[]>([]);

// Coming from a serial's detail page (?code=...): the signed QR is looked up
// so the operator does not have to paste it by hand.
onMounted(async () => {
    distributors.value = await catalogApi.distributors();
    const code = route.query.code;
    if (typeof code === "string" && code) {
        form.value.qr = (await serialApi.qr(code)).qr;
    }
});

const sourceOptions = ["FACTORY", "WAREHOUSE", "DISTRIBUTOR", "CASHIER", "CONSUMER"].map((s) => ({ label: s, value: s }));
// CLAIMED is not offered: points are only paid through the Loyalty claim, a scan would burn the unit.
const targetOptions = ["IN_WAREHOUSE", "DISTRIBUTED", "SOLD"].map((s) => ({ label: s, value: s }));
const distributorOptions = computed(() => [
    { label: "(tidak ada)", value: "" },
    ...distributors.value.map((d) => ({ label: `${d.name} (${d.region_code})`, value: d.id })),
]);

async function submit(): Promise<void> {
    const f = form.value;
    const body: ScanBody = {
        qr: f.qr.trim(),
        source: f.source,
        target_status: f.target_status,
        distributor_id: toNumberOrNull(f.distributor_id),
        region_code: f.region_code || null,
        lat: toNumberOrNull(f.lat),
        lng: toNumberOrNull(f.lng),
        actor: f.actor || null,
    };
    result.value = null;
    await action.run(async () => {
        result.value = await serialApi.scan(body);
    }, "Scan berhasil dicatat");
}
</script>

<template>
    <PageLayout title="Scan" subtitle="Catat perpindahan status serial (gudang, distributor, kasir)">
        <div class="card max-w-2xl space-y-4 p-6">
            <FormControl v-model="form.qr" label="QR (kode.tanda-tangan)" placeholder="B-001-P001-C001-U001.ab12..." />
            <div class="grid grid-cols-2 gap-3">
                <Select v-model="form.source" :options="sourceOptions" label="Sumber scan" />
                <Select v-model="form.target_status" :options="targetOptions" label="Status tujuan" />
            </div>
            <Select v-model="form.distributor_id" :options="distributorOptions" label="Distributor (untuk DISTRIBUTED)" />
            <div class="grid grid-cols-3 gap-3">
                <FormControl v-model="form.region_code" label="Region" placeholder="mis. JKT" />
                <FormControl v-model="form.lat" type="number" label="Latitude" />
                <FormControl v-model="form.lng" type="number" label="Longitude" />
            </div>
            <FormControl v-model="form.actor" label="Aktor (opsional)" />
            <Button theme="blue" variant="solid" label="Catat scan" :loading="action.loading.value" :disabled="!form.qr" @click="submit" />

            <div v-if="result" class="card flex items-center gap-2 p-4 text-sm">
                <span class="font-medium">{{ result.code }}</span> ({{ result.level }}) sekarang
                <StatusBadge :status="result.status" />
            </div>
        </div>
    </PageLayout>
</template>
