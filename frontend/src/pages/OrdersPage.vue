<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, Dialog, FormControl, Select, TabButtons } from "frappe-ui";
import { useRouter } from "vue-router";
import { catalogApi } from "@/api/catalog";
import { stockApi, type CreateOrderBody } from "@/api/stock";
import type { Location, Order, OrderListItem } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { useAction } from "@/composables/useAction";
import { useLoader } from "@/composables/useLoader";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { formatDateTime } from "@/utils/format";

const router = useRouter();
const view = ref<"all" | "compensation">("all");
const viewTabs = [
    { value: "all", label: "Semua order" },
    { value: "compensation", label: "Perlu kompensasi" },
];

const list = usePagedList(stockApi.orders, { status: "", channel: "", sku: "" });
const compensation = useLoader(stockApi.needsCompensation);

const statusOptions = ["", "CREATED", "PAID", "ALLOCATED", "FULFILLED", "CANCELLED", "EXPIRED", "NEEDS_COMPENSATION"].map(
    (s) => ({ label: s || "Semua status", value: s }),
);
const channelOptions = ["", "D2C", "MARKETPLACE", "POS"].map((c) => ({ label: c || "Semua channel", value: c }));

const columns: Column[] = [
    { key: "id", label: "#", width: "5rem" },
    { key: "channel", label: "Channel", width: "9rem" },
    { key: "status", label: "Status", width: "11rem" },
    { key: "item_count", label: "Item", width: "5rem", align: "right" },
    { key: "total_qty", label: "Total qty", width: "6rem", align: "right" },
    { key: "created_at", label: "Dibuat" },
    { key: "expires_at", label: "Kedaluwarsa" },
];
const compensationColumns: Column[] = [
    { key: "id", label: "#", width: "5rem" },
    { key: "channel", label: "Channel", width: "9rem" },
    { key: "status", label: "Status", width: "11rem" },
    { key: "items", label: "Item" },
    { key: "expires_at", label: "Kedaluwarsa" },
];

const openOrder = (row: { id: number }) => router.push(`/orders/${row.id}`);

// --- Expire stale orders (admin sweep) ---
const sweep = useAction();
async function expireStale(): Promise<void> {
    const ok = await sweep.run(
        stockApi.expireStaleOrders,
        (r) => `${r.expired} order basi di-expire`,
    );
    if (ok) {
        await list.reload();
        await compensation.reload();
    }
}

// --- Create order dialog ---
interface ItemDraft {
    sku: string;
    location_id: string;
    qty: string;
}
const createOpen = ref(false);
const channel = ref<CreateOrderBody["channel"]>("D2C");
const draftItems = ref<ItemDraft[]>([{ sku: "", location_id: "", qty: "1" }]);
const skus = ref<string[]>([]);
const locations = ref<Location[]>([]);
const creating = useAction();

onMounted(async () => {
    [skus.value, locations.value] = await Promise.all([catalogApi.skus(), catalogApi.locations()]);
});

const skuOptions = computed(() => skus.value.map((s) => ({ label: s, value: s })));
const locationOptions = computed(() => locations.value.map((l) => ({ label: `${l.name} (${l.type})`, value: l.id })));
const canCreate = computed(() =>
    draftItems.value.every((i) => i.sku && i.location_id && Number(i.qty) > 0),
);

function openCreate(): void {
    channel.value = "D2C";
    draftItems.value = [{ sku: "", location_id: "", qty: "1" }];
    createOpen.value = true;
}

async function submitCreate(): Promise<void> {
    // Fresh key per dialog submit. If the request is retried by the network,
    // the backend sees the same key; a new click is a new order on purpose.
    const key = crypto.randomUUID();
    const body: CreateOrderBody = {
        channel: channel.value,
        items: draftItems.value.map((i) => ({ sku: i.sku, location_id: Number(i.location_id), qty: Number(i.qty) })),
    };
    let created: Order | undefined;
    const ok = await creating.run(async () => {
        created = await stockApi.createOrder(body, key);
        return created;
    }, "Order dibuat");
    if (ok && created) {
        createOpen.value = false;
        await router.push(`/orders/${created.id}`);
    }
}
</script>

<template>
    <PageLayout title="Order" subtitle="Order D2C, marketplace, dan POS" :error="view === 'all' ? list.error.value : compensation.error.value">
        <template #actions>
            <Button label="Expire order basi" :loading="sweep.loading.value" @click="expireStale" />
            <Button theme="blue" variant="solid" label="Order baru" icon-left="lucide-plus" @click="openCreate" />
        </template>

        <TabButtons v-model="view" :options="viewTabs" />

        <template v-if="view === 'all'">
            <div class="filter-bar">
                <div class="w-52"><Select v-model="list.filters.status" :options="statusOptions" label="Status" /></div>
                <div class="w-52"><Select v-model="list.filters.channel" :options="channelOptions" label="Channel" /></div>
                <div class="w-48"><FormControl v-model="list.filters.sku" label="SKU" /></div>
            </div>
            <DataTable
                :columns="columns"
                :rows="list.items.value"
                :row-key="(r: OrderListItem) => r.id"
                :loading="list.loading.value"
                clickable
                @row-click="openOrder"
            >
                <template #cell-status="{ row }"><StatusBadge :status="row.status" /></template>
                <template #cell-created_at="{ row }">{{ formatDateTime(row.created_at) }}</template>
                <template #cell-expires_at="{ row }">{{ formatDateTime(row.expires_at) }}</template>
            </DataTable>
            <PaginationBar v-model:offset="list.offset.value" :total="list.total.value" :limit="PAGE_SIZE" />
        </template>

        <template v-else>
            <p class="text-p-sm text-ink-gray-5">
                Order online yang kalah dari penjualan POS (kasir menang). Butuh refund manual.
            </p>
            <DataTable
                :columns="compensationColumns"
                :rows="compensation.data.value ?? []"
                :row-key="(r: Order) => r.id"
                :loading="compensation.loading.value"
                empty-text="Tidak ada order yang perlu kompensasi."
                clickable
                @row-click="openOrder"
            >
                <template #cell-status="{ row }"><StatusBadge :status="row.status" /></template>
                <template #cell-items="{ row }">{{ row.items.map((i: Order['items'][number]) => `${i.sku} ×${i.qty}`).join(", ") }}</template>
                <template #cell-expires_at="{ row }">{{ formatDateTime(row.expires_at) }}</template>
            </DataTable>
        </template>

        <Dialog v-model="createOpen" title="Order baru" size="lg">
            <template #default>
                <div class="space-y-4">
                    <Select
                        v-model="channel"
                        :options="['D2C', 'MARKETPLACE', 'POS'].map((c) => ({ label: c, value: c }))"
                        label="Channel"
                    />
                    <div v-for="(item, index) in draftItems" :key="index" class="flex items-end gap-2">
                        <div class="flex-1"><Select v-model="item.sku" :options="skuOptions" label="SKU" placeholder="Pilih SKU" /></div>
                        <div class="flex-1">
                            <Select v-model="item.location_id" :options="locationOptions" label="Lokasi" placeholder="Pilih lokasi" />
                        </div>
                        <div class="w-20"><FormControl v-model="item.qty" type="number" label="Qty" /></div>
                        <Button
                            variant="ghost"
                            icon="lucide-x"
                            :disabled="draftItems.length === 1"
                            @click="draftItems.splice(index, 1)"
                        />
                    </div>
                    <Button label="Tambah item" icon-left="lucide-plus" @click="draftItems.push({ sku: '', location_id: '', qty: '1' })" />
                </div>
            </template>
            <template #actions>
                <Button theme="blue" variant="solid" label="Buat order" :loading="creating.loading.value" :disabled="!canCreate" @click="submitCreate" />
            </template>
        </Dialog>
    </PageLayout>
</template>
