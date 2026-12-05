<script setup lang="ts">
import { computed } from "vue";

export type Tone = "gray" | "blue" | "green" | "amber" | "red" | "violet";

const props = defineProps<{ label: string; tone?: Tone }>();

// Full class strings (not built from the tone name) so Tailwind can see them.
const TONES: Record<Tone, { pill: string; dot: string }> = {
    gray: { pill: "bg-[#f2f4f7] text-[#344054] ring-[#d0d5dd]", dot: "bg-[#98a2b3]" },
    blue: { pill: "bg-[#eef4ff] text-[#3538cd] ring-[#c7d7fe]", dot: "bg-[#6172f3]" },
    green: { pill: "bg-[#ecfdf3] text-[#067647] ring-[#abefc6]", dot: "bg-[#17b26a]" },
    amber: { pill: "bg-[#fffaeb] text-[#b54708] ring-[#fedf89]", dot: "bg-[#f79009]" },
    red: { pill: "bg-[#fef3f2] text-[#b42318] ring-[#fecdca]", dot: "bg-[#f04438]" },
    violet: { pill: "bg-[#f4f3ff] text-[#5925dc] ring-[#d9d6fe]", dot: "bg-[#7a5af8]" },
};

const tone = computed(() => TONES[props.tone ?? "gray"]);
</script>

<template>
    <span
        class="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset"
        :class="tone.pill"
    >
        <span class="size-1.5 rounded-full" :class="tone.dot" />
        {{ label }}
    </span>
</template>
