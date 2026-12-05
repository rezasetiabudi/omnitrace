import { onMounted, ref, type Ref } from "vue";
import { errorMessage } from "@/utils/format";

// For pages that load one thing (not a paged list): data + loading + error.
export function useLoader<T>(fetcher: () => Promise<T>) {
    const data = ref(null) as Ref<T | null>;
    const loading = ref(false);
    const error = ref("");

    async function load(): Promise<void> {
        loading.value = true;
        error.value = "";
        try {
            data.value = await fetcher();
        } catch (e) {
            error.value = errorMessage(e);
        } finally {
            loading.value = false;
        }
    }

    onMounted(load);
    return { data, loading, error, reload: load };
}
