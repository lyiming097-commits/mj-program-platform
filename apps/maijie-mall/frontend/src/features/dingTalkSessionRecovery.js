import { API_BASE_URL, DING_CORP_ID } from "../config";
import * as sessionStore from "../session";
import { createDingTalkSessionRecovery } from "./dingTalkSessionRecoveryCore";

const recovery = createDingTalkSessionRecovery({
  apiBaseUrl: API_BASE_URL,
  corpId: DING_CORP_ID,
  sessionStore,
});

export const { isDingTalkContainer, validateOrRecoverLoginSession } = recovery;
export { loginSessionPrincipalKey } from "./dingTalkSessionRecoveryCore";
