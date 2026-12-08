<template>
  <Teleport to="body"><div id="prototype-preview-page-host" data-preview-page-host/></Teleport>
</template>

<style>
[data-preview-page-underlay] { display:none !important; }
#prototype-preview-page-host:empty { display:none; }
#prototype-preview-page-host:not(:empty) { position:fixed; inset:0; z-index:0; background:var(--mj-surface,#fff); }
</style>
