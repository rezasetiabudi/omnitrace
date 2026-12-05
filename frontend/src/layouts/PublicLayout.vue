<template>
    <!-- Consumers open this on a phone: one narrow column, no sidebar. -->
    <div class="min-h-screen bg-gradient-to-b from-[#eef0ff] to-[#f4f5f8]">
        <div class="mx-auto max-w-md px-4 py-10">
            <div class="mb-8 flex items-center justify-center gap-2">
                <div class="flex size-8 items-center justify-center rounded-5 bg-[#4f46e5] text-white">
                    <span class="lucide-scan-line size-4" />
                </div>
                <span class="text-sm font-semibold text-ink-gray-9">OmniTrace</span>
            </div>
            <slot />
        </div>
    </div>
</template>
