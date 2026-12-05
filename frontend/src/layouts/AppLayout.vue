<script setup lang="ts">
import { Sidebar, SidebarHeader, SidebarItem, SidebarLabel } from "frappe-ui";
</script>

<template>
    <div class="flex h-screen bg-surface-white">
        <Sidebar>
            <SidebarHeader title="OmniTrace" subtitle="Operations console" />
            <div class="flex-1 overflow-y-auto">
                <SidebarItem label="Command Center" icon="lucide-layout-dashboard" route="/" />

                <SidebarLabel>Stok & Order</SidebarLabel>
                <SidebarItem label="Stok" icon="lucide-boxes" route="/inventory" />
                <SidebarItem label="Order" icon="lucide-shopping-cart" route="/orders" />

                <SidebarLabel>Serial & Distribusi</SidebarLabel>
                <SidebarItem label="Batch" icon="lucide-package" route="/batches" />
                <SidebarItem label="Serial" icon="lucide-qr-code" route="/serials" />
                <SidebarItem label="Scan" icon="lucide-scan-line" route="/scan" />
                <SidebarItem label="Anomali" icon="lucide-shield-alert" route="/anomalies" />

                <SidebarLabel>Retail</SidebarLabel>
                <SidebarItem label="POS" icon="lucide-store" route="/pos" />
                <SidebarItem label="Loyalty" icon="lucide-gift" route="/loyalty" />

                <SidebarLabel>Publik</SidebarLabel>
                <SidebarItem label="Verifikasi produk" icon="lucide-badge-check" route="/verify" />
            </div>
        </Sidebar>
        <div class="min-w-0 flex-1"><slot /></div>
    </div>
</template>
