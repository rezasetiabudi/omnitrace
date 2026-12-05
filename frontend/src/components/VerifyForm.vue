<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Button, FormControl } from "frappe-ui";
import { serialApi } from "@/api/serial";
import type { Verdict } from "@/api/types";
import { errorMessage } from "@/utils/format";

// The verify form and its verdict. Shared by the console page (inside the
// sidebar layout) and the public page (full screen, for consumers' phones),
// so both always show the same result.
const qr = defineModel<string>("qr", { default: "" });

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

// A QR in the URL means the hologram was scanned: check straight away.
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
    <div class="space-y-5">
        <div class="card space-y-4 p-5">
            <FormControl v-model="qr" label="Kode pada hologram" placeholder="B-001-P001-C001-U001.ab12..." />
            <Button class="w-full" theme="blue" variant="solid" label="Periksa" :loading="loading" :disabled="!qr" @click="check" />
        </div>

        <p v-if="error" class="text-center text-sm text-ink-red-4">{{ error }}</p>

        <div v-if="verdict" class="rounded-6 border p-8 text-center shadow-sm" :class="VERDICT_STYLE[verdict.verdict].box">
            <p class="text-2xl font-semibold">{{ VERDICT_STYLE[verdict.verdict].title }}</p>
            <p class="mt-2 text-sm text-ink-gray-7">{{ verdict.reason }}</p>
        </div>
    </div>
</template>
