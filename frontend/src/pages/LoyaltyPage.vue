<script setup lang="ts">
import { ref } from "vue";
import { Button, Dialog, FormControl } from "frappe-ui";
import { loyaltyApi } from "@/api/pos";
import type { HeldClaim, LoyaltyClaim } from "@/api/types";
import DataTable, { type Column } from "@/components/DataTable.vue";
import PageLayout from "@/components/PageLayout.vue";
import PaginationBar from "@/components/PaginationBar.vue";
import { useAction } from "@/composables/useAction";
import { PAGE_SIZE, usePagedList } from "@/composables/usePagedList";
import { errorMessage, formatDateTime } from "@/utils/format";

const list = usePagedList(loyaltyApi.claims, { account_id: "", serial_code: "" });

const columns: Column[] = [
    { key: "claimed_at", label: "Waktu klaim", width: "12rem" },
    { key: "account_id", label: "Akun" },
    { key: "serial_code", label: "Serial" },
    { key: "points", label: "Poin", width: "6rem", align: "right" },
];

// --- Held claims (anomaly detected, waiting for a reviewer) ---
const heldList = usePagedList(loyaltyApi.heldClaims, { status: "PENDING" });
const heldColumns: Column[] = [
    { key: "created_at", label: "Waktu", width: "12rem" },
    { key: "account_id", label: "Akun" },
    { key: "serial_code", label: "Serial" },
    { key: "reason", label: "Alasan ditahan" },
    { key: "actions", label: "", width: "13rem", align: "right" },
];
const reviewing = useAction();
async function review(row: HeldClaim, decision: "approve" | "reject"): Promise<void> {
    const note = window.prompt(decision === "approve" ? "Catatan persetujuan (opsional)" : "Alasan penolakan (opsional)") ?? null;
    if (note === null) return;
    const ok = await reviewing.run(
        () => loyaltyApi.reviewHeld(row.id, decision, note),
        () => (decision === "approve" ? "Klaim disetujui, poin ditambahkan" : "Klaim ditolak"),
    );
    if (ok) await Promise.all([heldList.reload(), list.reload()]);
}

// --- Points lookup ---
const lookupId = ref("");
const summary = ref<Record<string, unknown> | null>(null);
const lookupError = ref("");
// Accounts only exist through their claims, so IDs are picked from the table below.
async function checkAccount(accountId: string): Promise<void> {
    lookupId.value = accountId;
    await lookup();
}
async function lookup(): Promise<void> {
    lookupError.value = "";
    summary.value = null;
    try {
        summary.value = await loyaltyApi.points(lookupId.value);
    } catch (e) {
        lookupError.value = errorMessage(e);
    }
}

// --- Claim dialog ---
const claimOpen = ref(false);
const claim = ref({ qr: "", account_id: "" });
const claiming = useAction();
async function submitClaim(): Promise<void> {
    const ok = await claiming.run(
        () => loyaltyApi.claim({ qr: claim.value.qr.trim(), account_id: claim.value.account_id.trim() }),
        (r) => (r.already_claimed_by_you ? "Sudah pernah diklaim akun ini" : `${r.points} poin ditambahkan`),
    );
    if (ok) {
        claimOpen.value = false;
        claim.value = { qr: "", account_id: "" };
        await list.reload();
    }
}
</script>

<template>
    <PageLayout title="Loyalty" subtitle="Poin hanya untuk unit yang sudah terjual" :error="list.error.value">
        <template #actions>
            <Button theme="blue" variant="solid" label="Klaim poin" icon-left="lucide-gift" @click="claimOpen = true" />
        </template>

        <section class="card space-y-3 p-5">
            <h2 class="section-title">Cek poin akun</h2>
            <div class="flex items-end gap-3">
                <div class="w-64"><FormControl v-model="lookupId" label="ID akun" placeholder="mis. pembeli-001" /></div>
                <Button label="Cek" :disabled="!lookupId" @click="lookup" />
            </div>
            <p v-if="lookupError" class="text-p-sm text-ink-red-4">{{ lookupError }}</p>
            <p v-if="!summary && !lookupError" class="text-p-sm text-ink-gray-5">
                Belum tahu ID akunnya? Klik salah satu ID pada kolom Akun di tabel di bawah.
            </p>
            <div v-if="summary" class="text-p-sm">
                <p>
                    <b>{{ summary.account_id }}</b>: <b>{{ summary.points }}</b> poin dari
                    <b>{{ summary.claims }}</b> klaim
                </p>
                <p v-if="summary.claims === 0" class="mt-1 text-ink-amber-4">
                    Tidak ada klaim atas ID ini. Akun hanya tercatat setelah klaim pertamanya, jadi pastikan
                    ejaan ID sama persis dengan yang ada di tabel klaim.
                </p>
            </div>
        </section>

        <section class="card space-y-3 p-5">
            <h2 class="section-title">Klaim menunggu peninjauan</h2>
            <p class="text-p-sm text-ink-gray-5">
                Klaim ditahan kalau terdeteksi anomali (mis. perjalanan mustahil). Poin baru dibayar setelah disetujui.
            </p>
            <DataTable :columns="heldColumns" :rows="heldList.items.value" :row-key="(c: HeldClaim) => c.id" :loading="heldList.loading.value">
                <template #cell-created_at="{ row }">{{ formatDateTime(row.created_at) }}</template>
                <template #cell-actions="{ row }">
                    <div class="flex justify-end gap-2">
                        <Button size="sm" label="Setujui" :loading="reviewing.loading.value" @click="review(row, 'approve')" />
                        <Button size="sm" theme="red" label="Tolak" :loading="reviewing.loading.value" @click="review(row, 'reject')" />
                    </div>
                </template>
            </DataTable>
        </section>

        <div class="filter-bar">
            <div class="w-56"><FormControl v-model="list.filters.account_id" label="Filter akun" /></div>
            <div class="w-64"><FormControl v-model="list.filters.serial_code" label="Filter serial" /></div>
        </div>
        <DataTable :columns="columns" :rows="list.items.value" :row-key="(c: LoyaltyClaim) => c.id" :loading="list.loading.value">
            <template #cell-claimed_at="{ row }">{{ formatDateTime(row.claimed_at) }}</template>
            <template #cell-account_id="{ row }">
                <button class="underline underline-offset-2 hover:text-ink-gray-7" @click="checkAccount(row.account_id)">
                    {{ row.account_id }}
                </button>
            </template>
        </DataTable>
        <PaginationBar v-model:offset="list.offset.value" :total="list.total.value" :limit="PAGE_SIZE" />

        <Dialog v-model="claimOpen" title="Klaim poin" size="sm">
            <template #default>
                <div class="space-y-3">
                    <FormControl v-model="claim.qr" label="QR serial" />
                    <FormControl v-model="claim.account_id" label="ID akun" />
                </div>
            </template>
            <template #actions>
                <Button theme="blue" variant="solid" label="Klaim" :loading="claiming.loading.value" :disabled="!claim.qr || !claim.account_id" @click="submitClaim" />
            </template>
        </Dialog>
    </PageLayout>
</template>
