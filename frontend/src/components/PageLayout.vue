<script setup lang="ts">
import { ErrorMessage } from "frappe-ui";

defineProps<{ title: string; subtitle?: string; error?: string }>();
</script>

<template>
    <div class="flex h-full flex-col">
        <header
            class="flex min-h-12 items-center justify-between gap-4 border-b border-outline-gray-1 px-6 py-2"
        >
            <div>
                <h1 class="text-lg font-semibold text-ink-gray-9">{{ title }}</h1>
                <p v-if="subtitle" class="text-p-sm text-ink-gray-5">{{ subtitle }}</p>
            </div>
            <div class="flex items-center gap-2"><slot name="actions" /></div>
        </header>
        <main class="flex-1 space-y-4 overflow-y-auto p-6">
            <ErrorMessage v-if="error" :message="error" />
            <slot />
        </main>
    </div>
</template>
