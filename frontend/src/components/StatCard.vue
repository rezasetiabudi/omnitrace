<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
    label: string;
    value: string | number;
    hint?: string;
    icon?: string;
    // "danger" is for numbers that mean something is wrong when above zero.
    tone?: "default" | "danger";
}>();

const iconBox = computed(() =>
    props.tone === "danger" ? "bg-[#fef3f2] text-[#d92d20]" : "bg-[#eef4ff] text-[#4f46e5]",
);
</script>

<template>
    <div class="card flex items-start justify-between gap-3 p-5">
        <div class="min-w-0">
            <p class="meta-label">{{ label }}</p>
            <p
                class="mt-2 text-3xl font-semibold tabular-nums tracking-tight"
                :class="tone === 'danger' ? 'text-[#d92d20]' : 'text-ink-gray-9'"
            >
                {{ value }}
            </p>
            <p v-if="hint" class="mt-1 text-sm text-ink-gray-5">{{ hint }}</p>
        </div>
        <div v-if="icon" class="flex size-10 shrink-0 items-center justify-center rounded-5" :class="iconBox">
            <span :class="[icon, 'size-5']" />
        </div>
    </div>
</template>
