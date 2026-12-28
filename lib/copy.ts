/** Copies text. On an address without https, for example a phone that opens a computer on the same Wi-Fi, the browser has no clipboard: then it fails like any other error, so that the page can say it. */
export const copyText = (text: string): Promise<void> => (navigator.clipboard as Clipboard | undefined)?.writeText(text) ?? Promise.reject(new Error("no clipboard"));
