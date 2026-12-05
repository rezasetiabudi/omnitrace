<script setup lang="ts">
import { Badge } from "frappe-ui";
import { statusTheme } from "@/utils/format";

defineProps<{ status: string }>();
</script>

<template>
    <Badge :label="status" :theme="statusTheme(status)" variant="subtle" />
</template>
