<script setup lang="ts">
import { ref } from "vue";
import VerifyForm from "@/components/VerifyForm.vue";

// Full-screen version for consumers (phone camera -> /p/verify/<qr>).
// It is rendered by PublicLayout: no sidebar, one narrow column.
const props = defineProps<{ qr?: string }>();
const qr = ref(props.qr ?? "");
</script>

<template>
    <div class="space-y-6">
        <header class="text-center">
            <h1 class="text-2xl font-semibold tracking-tight text-ink-gray-9">Verifikasi produk</h1>
            <p class="mt-1 text-sm text-ink-gray-5">Pastikan produk yang kamu beli asli.</p>
        </header>
        <VerifyForm v-model:qr="qr" />
    </div>
</template>
