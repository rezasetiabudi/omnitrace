import { onMounted, reactive, ref, watch, type Ref } from "vue";
import type { Query } from "@/api/client";
import type { Page } from "@/api/types";
import { errorMessage } from "@/utils/format";

export const PAGE_SIZE = 20;

// Shared state for every list page: filters + offset in, rows + total out.
// Changing a filter always goes back to the first page, otherwise the user
// could end up on offset 40 of a result that now has only 3 rows.
export function usePagedList<T>(
    fetcher: (query: Query) => Promise<Page<T>>,
    initialFilters: Record<string, string> = {},
) {
    // Filters are always strings (they come from text boxes and dropdowns);
    // "" means "no filter" and is dropped by the HTTP client.
    const filters = reactive<Record<string, string | number>>({ ...initialFilters });
    const offset = ref(0);
    const items = ref([]) as Ref<T[]>;
    const total = ref(0);
    const loading = ref(false);
    const error = ref("");

    async function load(): Promise<void> {
        loading.value = true;
        error.value = "";
        try {
            const page = await fetcher({
                ...filters,
                limit: PAGE_SIZE,
                offset: offset.value,
            });
            items.value = page.items;
            total.value = page.total;
        } catch (e) {
            error.value = errorMessage(e);
        } finally {
            loading.value = false;
        }
    }

    watch(filters, () => {
        offset.value = 0;
        void load();
    });
    watch(offset, () => void load());
    onMounted(load);

    return { filters, offset, items, total, loading, error, reload: load };
}
