<script setup lang="ts">
import { computed } from "vue";
import { Button, LoadingText } from "frappe-ui";
import { stockApi, type OrderAction } from "@/api/stock";
import type { OrderItem } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useAction } from "@/composables/useAction";
import { useLoader } from "@/composables/useLoader";
import { formatDateTime } from "@/utils/format";

const props = defineProps<{ id: string }>();
const orderId = Number(props.id);

const { data: order, loading, error, reload } = useLoader(() => stockApi.order(orderId));
const action = useAction();

// Mirrors ORDER_TRANSITIONS in app/stock/service.py. It only decides which
// buttons to show; the backend still rejects an invalid transition.
const ACTIONS_BY_STATUS: Record<string, { action: OrderAction; label: string; variant: "solid" | "subtle" }[]> = {
    CREATED: [
        { action: "pay", label: "Tandai dibayar", variant: "solid" },
        { action: "cancel", label: "Batalkan", variant: "subtle" },
    ],
    PAID: [
        { action: "allocate", label: "Alokasikan", variant: "solid" },
        { action: "cancel", label: "Batalkan", variant: "subtle" },
    ],
    ALLOCATED: [
        { action: "fulfill", label: "Selesaikan (fulfill)", variant: "solid" },
        { action: "cancel", label: "Batalkan", variant: "subtle" },
    ],
    NEEDS_COMPENSATION: [{ action: "cancel", label: "Refund & batalkan", variant: "solid" }],
};
const availableActions = computed(() => ACTIONS_BY_STATUS[order.value?.status ?? ""] ?? []);

// Timeline: the normal path, with the current status highlighted.
const PATH = ["CREATED", "PAID", "ALLOCATED", "FULFILLED"];

const itemColumns: Column[] = [
    { key: "sku", label: "SKU" },
    { key: "location_id", label: "Lokasi #", width: "8rem", align: "right" },
    { key: "qty", label: "Qty", width: "6rem", align: "right" },
];

async function doAction(name: OrderAction): Promise<void> {
    const ok = await action.run(
        () => stockApi.orderAction(orderId, name),
        (r) =>
            r.restored_order_ids?.length
                ? `Status order diperbarui. Order D2C ${r.restored_order_ids.map((id) => `#${id}`).join(", ")} dipulihkan otomatis`
                : "Status order diperbarui",
    );
    if (ok) await reload();
}
</script>

<template>
    <PageLayout :title="`Order #${id}`" :error="error">
        <template #actions>
            <Button label="Kembali" icon-left="lucide-arrow-left" route="/orders" />
            <Button
                v-for="a in availableActions"
                :key="a.action"
                :label="a.label"
                :variant="a.variant"
                :theme="a.variant === 'solid' ? 'blue' : 'gray'"
                :loading="action.loading.value"
                @click="doAction(a.action)"
            />
        </template>

        <LoadingText v-if="loading && !order" />
        <template v-if="order">
            <div class="flex flex-wrap items-center gap-6">
                <div><p class="text-p-sm text-ink-gray-5">Status</p><StatusBadge :status="order.status" /></div>
                <div><p class="text-p-sm text-ink-gray-5">Channel</p><p>{{ order.channel }}</p></div>
                <div><p class="text-p-sm text-ink-gray-5">Kedaluwarsa</p><p>{{ formatDateTime(order.expires_at) }}</p></div>
            </div>

            <ol class="flex flex-wrap items-center gap-2 text-p-sm">
                <li v-for="step in PATH" :key="step" class="flex items-center gap-2">
                    <span
                        class="rounded-full px-3 py-1"
                        :class="step === order.status ? 'bg-surface-gray-7 text-ink-white' : 'bg-surface-gray-2 text-ink-gray-6'"
                    >
                        {{ step }}
                    </span>
                    <span v-if="step !== 'FULFILLED'" class="text-ink-gray-4">→</span>
                </li>
                <li v-if="!PATH.includes(order.status)"><StatusBadge :status="order.status" /></li>
            </ol>

            <DataTable :columns="itemColumns" :rows="order.items" :row-key="(_: OrderItem, i: number) => i" />
        </template>
    </PageLayout>
</template>
