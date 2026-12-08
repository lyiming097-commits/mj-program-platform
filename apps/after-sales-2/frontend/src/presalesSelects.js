import { defineComponent, h, inject, unref } from 'vue';
import { PlatformSelect, PlatformSearchSelect, PlatformTableFilterMenu, PlatformDatePicker } from '@platform-ui';

// Reuse the platform picker with a local theme, including its teleported menu.
// Other modules and the original mobile view keep the platform component intact.
function themedSelect(name, Legacy, searchable) {
  return defineComponent({
    name, inheritAttrs: false,
    setup(_, { attrs, slots }) {
      const desktop = inject('presalesDesktopTheme', false);
      return () => unref(desktop) ? h(PlatformTableFilterMenu, {
        ...attrs, mode:'search', size:attrs.size || 'filter', searchable:attrs.searchable ?? searchable,
        toggleOnClick:attrs.toggleOnClick ?? !searchable,
        commitOnSelect:true, clearable:searchable ? attrs.clearable !== false : false,
        class:['as-presales-select',attrs.class],
        menuWidthClass:['as-presales-theme as-presales-picker-menu',attrs.menuWidthClass || ''].join(' '),
      }, slots) : h(Legacy, attrs, slots);
    },
  });
}
export const PresalesSelect = themedSelect('PresalesSelect', PlatformSelect, false);
export const PresalesSearchSelect = themedSelect('PresalesSearchSelect', PlatformSearchSelect, true);

export const PresalesDatePicker = defineComponent({
  name:'PresalesDatePicker', inheritAttrs:false,
  setup(_, {attrs,slots}) {
    const desktop=inject('presalesDesktopTheme',false);
    return () => h(PlatformDatePicker, {...attrs, ...(unref(desktop) ? {
      menuWidthClass:['as-presales-theme as-presales-date-menu',attrs.menuWidthClass || ''].join(' '),
    } : {})}, slots);
  },
});
