<script setup lang="ts">
import { computed } from "vue";
import { statusTheme } from "@/utils/format";
import Pill from "./Pill.vue";

const props = defineProps<{ status: string }>();

// NEEDS_COMPENSATION -> "Needs compensation": readable, but the raw value
// stays in the data, so filters and API calls are unaffected.
const label = computed(() => {
    const text = props.status.replace(/_/g, " ").toLowerCase();
    return text.charAt(0).toUpperCase() + text.slice(1);
});
</script>

<template>
    <Pill :label="label" :tone="statusTheme(status)" />
</template>
