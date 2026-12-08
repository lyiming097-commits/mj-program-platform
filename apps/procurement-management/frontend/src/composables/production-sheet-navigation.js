export const productionSheetNavigationKey = Symbol('production-sheet-navigation');
export const productionSheetRouteKeys = ['productionOrder', 'productionSheet', 'productionLineIds', 'productionWorkshop', 'productionScope', 'productionPanel'];
export const closeProductionSheetRoute = () => Object.fromEntries(productionSheetRouteKeys.map(key => [key, null]));
