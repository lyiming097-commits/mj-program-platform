declare module '@platform-ui' {
  import type { DefineComponent } from 'vue'
  export const PlatformTopBar: DefineComponent<any, any, any>
  export const PlatformSidebar: DefineComponent<any, any, any>
  export const PlatformDetailDrawer: DefineComponent<any, any, any>
  export const PlatformUnsavedChangesDialog: DefineComponent<any, any, any>
  export const PlatformSearchSelect: DefineComponent<any, any, any>
  export const PlatformDetailEditPicker: DefineComponent<any, any, any>
  export const PlatformTableFilterMenu: DefineComponent<any, any, any>
  export function createPlatformSessionStore(options: any): any
  export function createPlatformApiClient(options: any): any
  export function loginSessionIdentityKey(session: any): string
  export function startSessionKeepAlive(options: any): () => void
}
declare module '@platform-ui/backdrop-dismiss.js' { export const backdropDismiss: any }
declare module '@platform-ui/directory-search.js' {
  export function matchesDirectorySearchKeyword(keyword: string, fields: {
    names?: string | string[]; ids?: string | string[];
    pinyin?: string | string[]; pinyinInitials?: string | string[];
  }): boolean
}
