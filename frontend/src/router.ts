import { createRouter, createWebHistory } from "vue-router";

declare module "vue-router" {
    interface RouteMeta {
        layout?: "app" | "public";
    }
}

// Pages are lazy-loaded so the public verify page does not download the
// whole admin console.
export const router = createRouter({
    history: createWebHistory(),
    routes: [
        { path: "/", component: () => import("@/pages/CommandCenterPage.vue") },
        { path: "/inventory", component: () => import("@/pages/InventoryPage.vue") },
        { path: "/orders", component: () => import("@/pages/OrdersPage.vue") },
        {
            path: "/orders/:id(\\d+)",
            component: () => import("@/pages/OrderDetailPage.vue"),
            props: true,
        },
        { path: "/batches", component: () => import("@/pages/BatchesPage.vue") },
        { path: "/serials", component: () => import("@/pages/SerialsPage.vue") },
        {
            path: "/serials/:code",
            component: () => import("@/pages/SerialDetailPage.vue"),
            props: true,
        },
        { path: "/scan", component: () => import("@/pages/ScanPage.vue") },
        { path: "/anomalies", component: () => import("@/pages/AnomaliesPage.vue") },
        { path: "/pos", component: () => import("@/pages/PosPage.vue") },
        { path: "/kasir", component: () => import("@/pages/KasirPage.vue") },
        { path: "/loyalty", component: () => import("@/pages/LoyaltyPage.vue") },
        { path: "/verify/:qr?", component: () => import("@/pages/VerifyPage.vue"), props: true },
        // Standalone full-screen page for consumers: separate URL, no sidebar.
        {
            path: "/p/verify/:qr?",
            component: () => import("@/pages/PublicVerifyPage.vue"),
            props: true,
            meta: { layout: "public" },
        },
    ],
});
