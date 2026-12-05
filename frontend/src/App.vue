<script setup lang="ts">
import { FrappeUIProvider } from "frappe-ui";
import { useRoute } from "vue-router";
import AppLayout from "@/layouts/AppLayout.vue";
import PublicLayout from "@/layouts/PublicLayout.vue";

const route = useRoute();
</script>

<template>
    <FrappeUIProvider>
        <component :is="route.meta.layout === 'public' ? PublicLayout : AppLayout">
            <!-- key = full path, so moving between two detail pages reloads data -->
            <router-view :key="route.fullPath" />
        </component>
    </FrappeUIProvider>
</template>
