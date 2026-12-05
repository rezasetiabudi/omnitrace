<script setup lang="ts">
import { ErrorMessage } from "frappe-ui";

defineProps<{ title: string; subtitle?: string; error?: string }>();
</script>

<template>
    <div class="flex h-full flex-col">
        <header
            class="flex min-h-[76px] items-center justify-between gap-4 border-b border-[#e4e7ec] bg-white px-8 py-4"
        >
            <div class="min-w-0">
                <h1 class="truncate text-xl font-semibold tracking-tight text-ink-gray-9">{{ title }}</h1>
                <p v-if="subtitle" class="mt-0.5 truncate text-sm text-ink-gray-5">{{ subtitle }}</p>
            </div>
            <div class="flex shrink-0 items-center gap-2"><slot name="actions" /></div>
        </header>
        <main class="flex-1 overflow-y-auto">
            <div class="mx-auto max-w-[1440px] space-y-6 p-8">
                <ErrorMessage v-if="error" :message="error" />
                <slot />
            </div>
        </main>
    </div>
</template>
