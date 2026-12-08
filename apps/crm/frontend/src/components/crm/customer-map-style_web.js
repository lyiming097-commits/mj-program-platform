// Shared desktop map boundaries: keep province and city outlines visible on the heatmap.
const outline = { borderColor: '#4B6B61', borderJoin: 'round', borderCap: 'round' };
// Vector paths and text stay sharp during CSS camera flights and city zoom.
export const MAP_CHART_INIT_OPTIONS = Object.freeze({ renderer: 'svg' });
// Zero-count regions share the desktop map canvas background.
export const MAP_BASE_COLOR = '#f3f6f4';
export const MAP_HEAT_COLORS = ['#cce6d8', '#8ec9a7', '#4ba574', '#288753', '#165733'];
export const MAP_BORDERS = {
  province: { ...outline, borderWidth: 0.8 },
  city: { ...outline, borderWidth: 0.6 },
  emphasis: { ...outline, borderColor: '#35594E', borderWidth: 1.3 },
};
// Selection changes only the outline and typography; heatmap fills stay unchanged.
export const MAP_CITY_SELECTION = {
  itemStyle: { ...outline, borderColor: '#a16207', borderWidth: 2.4 },
  label: { fontSize: 13, fontWeight: 700 },
};
