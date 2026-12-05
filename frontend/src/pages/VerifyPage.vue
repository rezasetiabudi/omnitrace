<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Button, FormControl } from "frappe-ui";
import { serialApi } from "@/api/serial";
import type { Verdict } from "@/api/types";
import { errorMessage } from "@/utils/format";

// Public page for consumers: no sidebar, one column, big verdict.
// The QR can come from the URL (/verify/<qr>), as when a hologram is scanned
// with a phone camera, or be typed in.
const props = defineProps<{ qr?: string }>();

const qr = ref(props.qr ?? "");
const verdict = ref<Verdict | null>(null);
const error = ref("");
const loading = ref(false);

async function check(): Promise<void> {
    loading.value = true;
    error.value = "";
    verdict.value = null;
    try {
        verdict.value = await serialApi.verify(qr.value.trim());
    } catch (e) {
        error.value = errorMessage(e);
    } finally {
        loading.value = false;
    }
}

onMounted(() => {
    if (qr.value) void check();
});

const VERDICT_STYLE: Record<Verdict["verdict"], { box: string; title: string }> = {
    ASLI: { box: "border-outline-green-2 bg-surface-green-1", title: "Produk asli" },
    MENCURIGAKAN: { box: "border-outline-red-2 bg-surface-red-1", title: "Mencurigakan" },
    "TIDAK DIKENAL": { box: "border-outline-amber-2 bg-surface-amber-1", title: "Tidak dikenal" },
};
</script>

<template>
    <div class="space-y-6">
        <header class="text-center">
            <h1 class="text-xl font-semibold">Verifikasi produk</h1>
            <p class="text-p-sm text-ink-gray-5">Pastikan produk yang kamu beli asli.</p>
        </header>

        <div class="space-y-3 rounded-lg bg-surface-white p-4">
            <FormControl v-model="qr" label="Kode pada hologram" placeholder="B-001-P001-C001-U001.ab12..." />
            <Button class="w-full" variant="solid" label="Periksa" :loading="loading" :disabled="!qr" @click="check" />
        </div>

        <p v-if="error" class="text-center text-p-sm text-ink-red-4">{{ error }}</p>

        <div v-if="verdict" class="rounded-lg border p-6 text-center" :class="VERDICT_STYLE[verdict.verdict].box">
            <p class="text-2xl font-semibold">{{ VERDICT_STYLE[verdict.verdict].title }}</p>
            <p class="mt-2 text-p-sm text-ink-gray-7">{{ verdict.reason }}</p>
        </div>
    </div>
</template>
