import {wrap} from './common.js';
import {batchRecordKind} from '../batchOutbound/catalog.js';

export function createBatchOutboundActions(context) {
  return {processOutboundBatch: input=>wrap(context,async ({stage,...payload})=>context.api.create(
    `operations/outbound-batches/${stage}`,{...payload,companyId:context.state.meta.companyId}),batchRecordKind(input.type))(input)};
}
