export const isAndroid = import.meta.env.MODE === 'android'

export function checkAppUpdate() {
  globalThis.FinLendUpdater?.check()
}
