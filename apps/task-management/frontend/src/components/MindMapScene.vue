<script setup>
// The slot owns the scene's reactive dependencies. Moving its outer viewport
// must not re-run the node/edge loops; content and selection still update it.
defineOptions({ inheritAttrs: false });
</script>

<template><slot /></template>
