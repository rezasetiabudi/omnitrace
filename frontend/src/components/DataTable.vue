<script setup lang="ts" generic="T extends object">
import { computed } from "vue";
import { LoadingText } from "frappe-ui";
import {
    List,
    ListCell,
    ListHeader,
    ListHeaderCell,
    ListRow,
    ListRows,
} from "frappe-ui/list";

export interface Column {
    key: string;
    label: string;
    // CSS grid track, e.g. "8rem". Default is a flexible column.
    width?: string;
    align?: "left" | "right";
}

const props = defineProps<{
    columns: Column[];
    rows: T[];
    rowKey: (row: T, index: number) => string | number;
    loading?: boolean;
    clickable?: boolean;
    emptyText?: string;
}>();

const emit = defineEmits<{ (e: "row-click", row: T): void }>();

const gridColumns = computed(() =>
    props.columns.map((c) => c.width ?? "minmax(0, 1fr)"),
);

function cellValue(row: T, key: string): string {
    const value = (row as Record<string, unknown>)[key];
    return value === null || value === undefined ? "-" : String(value);
}

function rowListeners(row: T): Record<string, () => void> {
    return props.clickable ? { click: () => emit("row-click", row) } : {};
}
</script>

<template>
    <div class="rounded-lg border border-outline-gray-1 bg-surface-white">
        <List :columns="gridColumns">
            <ListHeader>
                <ListHeaderCell
                    v-for="column in columns"
                    :key="column.key"
                    :class="column.align === 'right' ? 'justify-end' : ''"
                >
                    {{ column.label }}
                </ListHeaderCell>
            </ListHeader>
            <ListRows :items="rows" :row-key="rowKey" v-slot="{ item, value }">
                <ListRow :value="value" v-on="rowListeners(item)">
                    <ListCell
                        v-for="column in columns"
                        :key="column.key"
                        :class="column.align === 'right' ? 'justify-end' : ''"
                    >
                        <slot
                            :name="`cell-${column.key}`"
                            :row="item"
                            :value="cellValue(item, column.key)"
                        >
                            {{ cellValue(item, column.key) }}
                        </slot>
                    </ListCell>
                </ListRow>
            </ListRows>
        </List>
        <div v-if="loading" class="p-4"><LoadingText /></div>
        <p
            v-else-if="rows.length === 0"
            class="p-6 text-center text-p-sm text-ink-gray-5"
        >
            {{ emptyText ?? "Tidak ada data." }}
        </p>
    </div>
</template>
