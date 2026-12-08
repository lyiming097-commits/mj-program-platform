import {inject,provide} from 'vue';
const key=Symbol('production-scheduling-business');
export function provideProductionBusiness(value){provide(key,value);return value;}
export function useProcurementBusiness(){const value=inject(key);if(!value)throw new Error('生产排程尚未初始化');return value;}
