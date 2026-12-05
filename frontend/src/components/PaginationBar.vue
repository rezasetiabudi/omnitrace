<script setup lang="ts">
import { computed } from "vue";
import { Button } from "frappe-ui";

const props = defineProps<{ total: number; limit: number }>();
const offset = defineModel<number>("offset", { required: true });

const from = computed(() => (props.total === 0 ? 0 : offset.value + 1));
const to = computed(() => Math.min(offset.value + props.limit, props.total));
const hasPrev = computed(() => offset.value > 0);
const hasNext = computed(() => offset.value + props.limit < props.total);
</script>

<template>
    <div class="flex items-center justify-between py-3 text-p-sm text-ink-gray-6">
        <span>{{ from }}–{{ to }} dari {{ total }}</span>
        <div class="flex gap-2">
            <Button
                label="Sebelumnya"
                :disabled="!hasPrev"
                @click="offset = Math.max(0, offset - limit)"
            />
            <Button
                label="Berikutnya"
                :disabled="!hasNext"
                @click="offset = offset + limit"
            />
        </div>
    </div>
</template>
