import { fileURLToPath } from "node:url";
import vue from "@vitejs/plugin-vue";
import frappeui from "frappe-ui/vite";
import { defineConfig } from "vite";

// The frappe-ui plugin ships Frappe-specific helpers (dev proxy, Jinja boot
// data, build output into a Frappe app). This UI talks to a plain FastAPI
// backend, so they are switched off; only the generic helpers stay on.
export default defineConfig({
    plugins: [
        frappeui({
            frappeProxy: false,
            jinjaBootData: false,
            buildConfig: false,
        }),
        vue(),
    ],
    resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
    // Port must match the backend's default CORS_ORIGINS (http://localhost:5173).
    // Vite rejects unknown Host headers; the tunnel hostname is allowed explicitly.
    server: { port: 5173, strictPort: true, allowedHosts: ["omnitrace.rezasb.biz.id"] },
});
