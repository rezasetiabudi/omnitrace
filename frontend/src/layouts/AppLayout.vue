<script setup lang="ts">
import { BASE_URL } from "@/api/client";

interface NavItem {
    label: string;
    to: string;
    icon: string;
    // Only highlight on an exact URL match ("/" would otherwise match everything).
    exact?: boolean;
}

const sections: { label: string; items: NavItem[] }[] = [
    {
        label: "Ringkasan",
        items: [{ label: "Command Center", to: "/", icon: "lucide-layout-dashboard", exact: true }],
    },
    {
        label: "Stok & Order",
        items: [
            { label: "Stok", to: "/inventory", icon: "lucide-boxes" },
            { label: "Order", to: "/orders", icon: "lucide-shopping-cart" },
        ],
    },
    {
        label: "Serial & Distribusi",
        items: [
            { label: "Batch", to: "/batches", icon: "lucide-package" },
            { label: "Serial", to: "/serials", icon: "lucide-qr-code" },
            { label: "Scan", to: "/scan", icon: "lucide-scan-line" },
            { label: "Scan Mencurigakan", to: "/anomalies", icon: "lucide-shield-alert" },
        ],
    },
    {
        label: "Retail",
        items: [
            { label: "POS", to: "/pos", icon: "lucide-store" },
            { label: "Kasir Offline", to: "/kasir", icon: "lucide-wifi-off" },
            { label: "Loyalty", to: "/loyalty", icon: "lucide-gift" },
        ],
    },
    {
        label: "Publik",
        items: [{ label: "Verifikasi produk", to: "/verify", icon: "lucide-badge-check" }],
    },
];

const ACTIVE = "bg-white/10 text-white";
const IDLE = "text-[#98a2b3] hover:bg-white/5 hover:text-white";
</script>

<template>
    <div class="flex h-screen">
        <aside class="flex w-64 shrink-0 flex-col bg-[#0b1220]">
            <div class="flex h-16 items-center gap-3 px-5">
                <div class="flex size-9 items-center justify-center rounded-5 bg-[#4f46e5] text-white">
                    <span class="lucide-scan-line size-5" />
                </div>
                <div>
                    <p class="text-sm font-semibold leading-none text-white">OmniTrace</p>
                    <p class="mt-1 text-xs leading-none text-[#667085]">Operations console</p>
                </div>
            </div>

            <nav class="flex-1 space-y-6 overflow-y-auto px-3 py-4">
                <div v-for="section in sections" :key="section.label">
                    <p class="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                        {{ section.label }}
                    </p>
                    <router-link
                        v-for="item in section.items"
                        :key="item.to"
                        :to="item.to"
                        custom
                        v-slot="{ href, navigate, isActive, isExactActive }"
                    >
                        <a
                            :href="href"
                            class="flex items-center gap-3 rounded-5 px-3 py-2 text-sm font-medium transition-colors"
                            :class="(item.exact ? isExactActive : isActive) ? ACTIVE : IDLE"
                            @click="navigate"
                        >
                            <span :class="[item.icon, 'size-[18px] shrink-0']" />
                            {{ item.label }}
                        </a>
                    </router-link>
                </div>
            </nav>

            <div class="border-t border-white/10 p-4">
                <a
                    :href="`${BASE_URL}/docs`"
                    target="_blank"
                    rel="noopener"
                    class="flex items-center gap-2 text-xs text-[#667085] transition-colors hover:text-white"
                >
                    <span class="lucide-book-open size-4" />
                    Dokumentasi API
                </a>
            </div>
        </aside>

        <div class="min-w-0 flex-1"><slot /></div>
    </div>
</template>
