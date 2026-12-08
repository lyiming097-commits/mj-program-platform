import {computed,onScopeDispose,ref,toValue} from 'vue';
import {loginSessionIdentityKey} from '@platform-ui/session-keepalive.js';
import {loadLoginSession,LOGIN_SESSION_CHANGE_EVENT} from '../session.js';

// Include the actor/session as well as the effective business user for proxies.
export function useFilterCandidateIdentity(state) {
 const session=ref(loginSessionIdentityKey(loadLoginSession()));
 const update=()=>{session.value=loginSessionIdentityKey(loadLoginSession());};
 window.addEventListener(LOGIN_SESSION_CHANGE_EVENT,update);
 onScopeDispose(()=>window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT,update));
 return computed(()=>{const value=toValue(state);return JSON.stringify([session.value,value?.context?.userId,
  value?.server?.access?.userId,value?.context?.account,value?.server?.dataRevision]);});
}
