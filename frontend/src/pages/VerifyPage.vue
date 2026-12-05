<script setup lang="ts">
import { ref } from "vue";
import { Button } from "frappe-ui";
import PageLayout from "@/components/PageLayout.vue";
import VerifyForm from "@/components/VerifyForm.vue";

// Console version: same layout as every other page. The full-screen version
// for consumers lives at /p/verify; the link carries no code on purpose, so
// the same URL can be shared and the consumer types or scans their own.
const props = defineProps<{ qr?: string }>();
const qr = ref(props.qr ?? "");
</script>

<template>
    <PageLayout title="Verifikasi produk" subtitle="Cek keaslian produk dari kode pada hologram">
        <template #actions>
            <Button label="Tautan publik" icon-left="lucide-external-link" href="/p/verify" />
        </template>
        <div class="max-w-xl"><VerifyForm v-model:qr="qr" /></div>
    </PageLayout>
</template>
