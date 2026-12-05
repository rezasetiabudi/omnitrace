import { ref } from "vue";
import { toast } from "frappe-ui";
import { errorMessage } from "@/utils/format";

// Wraps a write call (POST) with a loading flag and a success/error toast.
// Returns true on success so the caller can close a dialog or reload a list.
// The success message can be built from the result (e.g. "3 order di-expire").
export function useAction() {
    const loading = ref(false);

    async function run<T>(
        action: () => Promise<T>,
        successMessage: string | ((result: T) => string),
    ): Promise<boolean> {
        loading.value = true;
        try {
            const result = await action();
            toast.success(
                typeof successMessage === "function"
                    ? successMessage(result)
                    : successMessage,
            );
            return true;
        } catch (e) {
            toast.error(errorMessage(e));
            return false;
        } finally {
            loading.value = false;
        }
    }

    return { loading, run };
}
